//! Pure state machine governing PTY read backpressure, SSE keepalive pings,
//! and terminal session timeouts.

use std::time::{Duration, Instant};

/// Maximum unacknowledged output bytes sent ahead of client `ack` calls.
const WINDOW: u64 = 256 * 1024;

/// Idle deadline waiting for the first subscriber or reconnection after the
/// last subscriber disconnects.
const UNSUBSCRIBED_LIMIT: Duration = Duration::from_secs(30);

/// Drain window for reading remaining PTY output after the child process exits.
const DRAIN_LIMIT: Duration = Duration::from_secs(1);

/// Deadline for the child process to exit after all PTY slave descriptors close.
const CLOSED_LIMIT: Duration = Duration::from_secs(3);

/// SSE heartbeat interval keeping reverse proxies in front of `uhttpd` from
/// closing idle event streams.
const HEARTBEAT: Duration = Duration::from_secs(30);

/// Terminal exit state determining whether the child still needs signaling.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum End {
    /// Child process already exited with this shell status code.
    Exited(i32),
    /// Child process is still running and must be signaled and reaped.
    Running,
}

/// Timer action due at or before a given `Instant`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Due {
    /// Session reached its termination deadline.
    End(End),
    /// Emit a `ping` notification carrying the current cumulative output offset.
    Ping(u64),
}

/// Lifecycle phase of the child shell and its slave PTY descriptors.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Shell {
    /// Slave PTY remains open; holds the unsubscribed timeout when no client is attached.
    Open(Option<Instant>),
    /// All slave PTY descriptors closed (`EIO`/EOF) while the child has not yet exited.
    Closed(Instant),
    /// Child exited with status code; draining any buffered PTY output until deadline.
    Exited(i32, Instant),
}

/// Pure session state decoupled from async I/O and wall-clock syscalls.
#[derive(Debug)]
pub(super) struct State {
    shell: Shell,
    sent: u64,
    acked: u64,
    ping: Option<Instant>,
}

impl State {
    /// Initializes state for a newly started session at `now`.
    pub(super) fn new(now: Instant) -> Self {
        Self {
            shell: Shell::Open(Some(now + UNSUBSCRIBED_LIMIT)),
            sent: 0,
            acked: 0,
            ping: None,
        }
    }

    /// Returns `true` when PTY output should be polled: a subscriber is
    /// attached, the slave PTY has not closed, and the unacknowledged window is
    /// not full.
    pub(super) fn is_reading(&self) -> bool {
        self.ping.is_some()
            && !matches!(self.shell, Shell::Closed(_))
            && self.sent - self.acked < WINDOW
    }

    /// Returns `true` while the child process has not yet reported exit.
    pub(super) fn is_running(&self) -> bool {
        !matches!(self.shell, Shell::Exited(..))
    }

    /// Returns the earliest pending timer deadline, if any.
    pub(super) fn next_due(&self) -> Option<Instant> {
        self.deadline().into_iter().chain(self.ping).min()
    }

    /// Pops the next action due at or before `now`, rescheduling `ping` by
    /// [`HEARTBEAT`] when a heartbeat fires.
    pub(super) fn pop_due(&mut self, now: Instant) -> Option<Due> {
        if self.deadline().is_some_and(|deadline| deadline <= now) {
            return Some(Due::End(self.end()));
        }
        self.ping.take_if(|ping| *ping <= now)?;
        self.ping = Some(now + HEARTBEAT);
        Some(Due::Ping(self.sent))
    }

    /// Updates subscriber attachment state.
    ///
    /// Schedules an immediate `ping` when a subscriber attaches so a newly
    /// connected page learns the current cumulative byte offset and advances
    /// `acked` past any output lost while unsubscribed.
    pub(super) fn subscribed(&mut self, active: bool, now: Instant) {
        self.ping = active.then_some(now);
        if let Shell::Open(deadline) = &mut self.shell {
            *deadline = (!active).then_some(now + UNSUBSCRIBED_LIMIT);
        }
    }

    /// Advances cumulative `sent` bytes by `count`, resets the heartbeat timer,
    /// and returns the new cumulative offset.
    pub(super) fn sent(&mut self, count: usize, now: Instant) -> u64 {
        self.sent = self
            .sent
            .saturating_add(u64::try_from(count).unwrap_or(u64::MAX));
        self.ping = self.ping.map(|_| now + HEARTBEAT);
        self.sent
    }

    /// Advances `acked` monotonically up to `end`, clamped to `self.sent`.
    pub(super) fn acknowledged(&mut self, end: u64) {
        self.acked = self.acked.max(end.min(self.sent));
    }

    /// Records PTY master EOF/`EIO`, ending immediately if the child already
    /// exited or starting [`CLOSED_LIMIT`] otherwise.
    pub(super) fn closed(&mut self, now: Instant) -> Option<End> {
        match self.shell {
            Shell::Exited(..) => return Some(self.end()),
            Shell::Open(_) => self.shell = Shell::Closed(now + CLOSED_LIMIT),
            Shell::Closed(_) => {}
        }
        None
    }

    /// Records child exit with `code`, ending immediately if the PTY slave is
    /// already closed or draining output for [`DRAIN_LIMIT`] otherwise.
    pub(super) fn exited(&mut self, code: i32, now: Instant) -> Option<End> {
        if matches!(self.shell, Shell::Closed(_)) {
            return Some(End::Exited(code));
        }
        self.shell = Shell::Exited(code, now + DRAIN_LIMIT);
        None
    }

    /// Returns the [`End`] state if the session terminates immediately.
    pub(super) fn end(&self) -> End {
        match self.shell {
            Shell::Exited(code, _) => End::Exited(code),
            Shell::Open(_) | Shell::Closed(_) => End::Running,
        }
    }

    fn deadline(&self) -> Option<Instant> {
        match self.shell {
            Shell::Open(deadline) => deadline,
            Shell::Closed(deadline) | Shell::Exited(_, deadline) => Some(deadline),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn followed(now: Instant) -> State {
        let mut state = State::new(now);
        state.subscribed(true, now);
        assert_eq!(state.pop_due(now), Some(Due::Ping(0)));
        state
    }

    #[test]
    fn a_full_window_waits_for_the_page() {
        let now = Instant::now();
        let mut state = followed(now);
        let end = state.sent(256 * 1024, now);
        assert!(!state.is_reading());
        state.acknowledged(end - 1);
        assert!(state.is_reading());
        // Over-acknowledgement clamps to bytes actually sent.
        state.acknowledged(u64::MAX);
        state.sent(1, now);
        assert_eq!((state.sent, state.acked), (end + 1, end));
    }

    #[test]
    fn output_lost_with_a_page_does_not_hold_the_next() {
        let now = Instant::now();
        let mut state = followed(now);
        let end = state.sent(256 * 1024, now);
        state.subscribed(false, now);
        state.subscribed(true, now);
        assert_eq!(state.next_due(), Some(now));
        assert_eq!(state.pop_due(now), Some(Due::Ping(end)));
        state.acknowledged(end);
        assert!(state.is_reading());
    }

    #[test]
    fn a_page_is_pinged_when_nothing_was_sent_for_long() {
        let now = Instant::now();
        let mut state = followed(now);
        let later = now + HEARTBEAT / 2;
        state.sent(7, later);
        assert_eq!(state.pop_due(now + HEARTBEAT), None);
        assert_eq!(state.pop_due(later + HEARTBEAT), Some(Due::Ping(7)));
        assert_eq!(state.next_due(), Some(later + 2 * HEARTBEAT));
    }

    #[test]
    fn a_terminal_no_page_follows_ends() {
        let now = Instant::now();
        let mut state = followed(now);
        assert_eq!(state.deadline(), None);
        state.subscribed(false, now);
        assert!(!state.is_reading());
        assert_eq!(state.pop_due(now), None);
        assert_eq!(
            state.pop_due(now + UNSUBSCRIBED_LIMIT),
            Some(Due::End(End::Running))
        );
    }

    #[test]
    fn a_shell_without_its_terminal_ends_whoever_follows() {
        let now = Instant::now();
        let mut state = followed(now);
        assert_eq!(state.closed(now), None);
        assert!(!state.is_reading());
        state.subscribed(false, now);
        state.subscribed(true, now);
        assert_eq!(
            state.pop_due(now + CLOSED_LIMIT),
            Some(Due::End(End::Running))
        );
        assert_eq!(state.exited(3, now), Some(End::Exited(3)));
    }

    #[test]
    fn a_shell_that_exited_ends_once_its_output_is_read() {
        let now = Instant::now();
        let mut state = followed(now);
        assert_eq!(state.exited(3, now), None);
        assert!(state.is_reading() && !state.is_running());
        assert_eq!(state.closed(now), Some(End::Exited(3)));
        assert_eq!(
            state.pop_due(now + DRAIN_LIMIT),
            Some(Due::End(End::Exited(3)))
        );
    }
}
