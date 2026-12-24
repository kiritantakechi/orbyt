//! A terminal's state: whether its output is read, when its page is asked how
//! far it is, and when the terminal ends. It has no terminal and no clock;
//! the session tells it what happened, and when.

use std::time::{Duration, Instant};

/// How many bytes of output are sent ahead of the page's acknowledgement.
const WINDOW: u64 = 256 * 1024;

/// How long a terminal waits for its first subscriber, or for the next.
const UNSUBSCRIBED_LIMIT: Duration = Duration::from_secs(30);

/// How long the output of a shell that exited is still read.
const DRAIN_LIMIT: Duration = Duration::from_secs(1);

/// How long a shell has to exit once every end of its terminal is closed.
const CLOSED_LIMIT: Duration = Duration::from_secs(3);

/// How long a subscription goes without a notification: proxies in front
/// of uhttpd close a stream that is silent for long.
const HEARTBEAT: Duration = Duration::from_secs(30);

/// Why a session ended, which decides how its shell is stopped.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum End {
    /// The shell exited with this code.
    Exited(i32),
    /// The shell runs on, and is hung up on.
    Running,
}

/// What a session does once it is due.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Due {
    /// The session is over.
    End(End),
    /// The page is told how far the output is, which it acknowledges.
    Ping(u64),
}

/// Where the shell and its terminal are, each state with when it ends the
/// session.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Shell {
    /// The shell has its terminal; the session ends then, unless a page
    /// follows it.
    Open(Option<Instant>),
    /// The shell runs on with every end of its terminal closed.
    Closed(Instant),
    /// The shell exited with this code, and what it wrote is still read.
    Exited(i32, Instant),
}

/// The state of a session while its shell runs.
#[derive(Debug)]
pub(super) struct State {
    shell: Shell,
    /// How many bytes of output were sent.
    sent: u64,
    /// Up to where of them the page is.
    acked: u64,
    /// When the page is told how far the output is; never without one.
    ping: Option<Instant>,
}

impl State {
    /// The state of a session that starts.
    pub(super) fn new(now: Instant) -> Self {
        Self {
            shell: Shell::Open(Some(now + UNSUBSCRIBED_LIMIT)),
            sent: 0,
            acked: 0,
            ping: None,
        }
    }

    /// Whether the output is read on: a page follows it, and is not too far
    /// behind.
    pub(super) fn is_reading(&self) -> bool {
        self.ping.is_some()
            && !matches!(self.shell, Shell::Closed(_))
            && self.sent - self.acked < WINDOW
    }

    /// Whether the shell has not exited yet.
    pub(super) fn is_running(&self) -> bool {
        !matches!(self.shell, Shell::Exited(..))
    }

    /// When something is due next.
    pub(super) fn next_due(&self) -> Option<Instant> {
        self.deadline().into_iter().chain(self.ping).min()
    }

    /// What is due by `now`. A ping is due again after [`HEARTBEAT`].
    pub(super) fn pop_due(&mut self, now: Instant) -> Option<Due> {
        if self.deadline().is_some_and(|deadline| deadline <= now) {
            return Some(Due::End(self.end()));
        }
        self.ping.take_if(|ping| *ping <= now)?;
        self.ping = Some(now + HEARTBEAT);
        Some(Due::Ping(self.sent))
    }

    /// The terminal gained its first page, or lost its last. What was on its
    /// way to an earlier page is lost with it: a new page is told at once how
    /// far the output is, so that its acknowledgement covers what no page gets.
    pub(super) fn subscribed(&mut self, active: bool, now: Instant) {
        self.ping = active.then_some(now);
        if let Shell::Open(deadline) = &mut self.shell {
            *deadline = (!active).then_some(now + UNSUBSCRIBED_LIMIT);
        }
    }

    /// `count` bytes of output are sent. Returns where the output is then.
    pub(super) fn sent(&mut self, count: usize, now: Instant) -> u64 {
        self.sent = self
            .sent
            .saturating_add(u64::try_from(count).unwrap_or(u64::MAX));
        self.ping = self.ping.map(|_| now + HEARTBEAT);
        self.sent
    }

    /// The page has taken the output up to `end`.
    pub(super) fn acknowledged(&mut self, end: u64) {
        self.acked = self.acked.max(end.min(self.sent));
    }

    /// Every end of the terminal is closed: the shell exited, or has to.
    pub(super) fn closed(&mut self, now: Instant) -> Option<End> {
        match self.shell {
            Shell::Exited(..) => return Some(self.end()),
            Shell::Open(_) => self.shell = Shell::Closed(now + CLOSED_LIMIT),
            Shell::Closed(_) => {}
        }
        None
    }

    /// The shell exited with `code`. The session ends with it, once what the
    /// shell wrote is read.
    pub(super) fn exited(&mut self, code: i32, now: Instant) -> Option<End> {
        if matches!(self.shell, Shell::Closed(_)) {
            return Some(End::Exited(code));
        }
        self.shell = Shell::Exited(code, now + DRAIN_LIMIT);
        None
    }

    /// How the session ends when it ends now.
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

    /// A session a page has followed since `now`, its first ping gone.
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
        // An acknowledgement of what was never sent covers what was.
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
