//! Direct outbound sockets carrying the router's proxy bypass packet mark.
//!
//! Marking every socket with `BYPASS_MARK` (`0x100`, `config/marks.tsv`) lets
//! packets leave directly before proxy interception rules, so subscriptions can
//! be fetched regardless of routing rules or whether a proxy backend is running.

use std::{
    io::{self, Read, Write},
    net::SocketAddr,
    time::{Duration, Instant},
};

use socket2::{Domain, Socket, Type};

/// Packet mark (`0x100`) exempted from transparent proxy interception.
pub(crate) const BYPASS_MARK: u32 = 0x100;

/// Monotonic deadline bounding multi-step socket operations.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Deadline(Instant);

/// Blocking connected socket marked with [`BYPASS_MARK`] and bounded by a
/// [`Deadline`].
#[derive(Debug)]
pub(crate) struct Direct {
    socket: Socket,
    deadline: Deadline,
}

impl Deadline {
    /// Returns a deadline `time` after `Instant::now()`.
    pub(crate) fn after(time: Duration) -> Self {
        Self(Instant::now() + time)
    }

    /// Returns the earlier of `self` and `time` from now.
    pub(crate) fn within(self, time: Duration) -> Self {
        let Self(end) = self;
        let Self(sooner) = Self::after(time);
        Self(end.min(sooner))
    }

    /// Returns the remaining duration before the deadline.
    ///
    /// # Errors
    ///
    /// Returns [`io::ErrorKind::TimedOut`] when fewer than 1 microsecond remains.
    fn left(self) -> io::Result<Duration> {
        let Self(end) = self;
        let left = end.saturating_duration_since(Instant::now());
        // Kernel socket timeouts have microsecond resolution where 0 disables the timeout.
        if left < Duration::from_micros(1) {
            Err(io::ErrorKind::TimedOut.into())
        } else {
            Ok(left)
        }
    }

    /// Retries `wait` across `EINTR`, passing the remaining duration on each
    /// attempt and normalizing `WouldBlock` timeouts to `TimedOut`.
    fn wait<T>(self, mut wait: impl FnMut(Duration) -> io::Result<T>) -> io::Result<T> {
        loop {
            match wait(self.left()?) {
                Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                    return Err(io::ErrorKind::TimedOut.into());
                }
                outcome => return outcome,
            }
        }
    }
}

impl Direct {
    /// Opens a `CLOEXEC` socket of `kind`, sets [`BYPASS_MARK`], and connects
    /// to `address` before `deadline`.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if socket creation, `SO_MARK` (`CAP_NET_ADMIN`),
    /// or `connect_timeout` fails.
    pub(crate) fn connect(address: SocketAddr, kind: Type, deadline: Deadline) -> io::Result<Self> {
        let socket = Socket::new(Domain::for_address(address), kind.cloexec(), None)?;
        socket.set_mark(BYPASS_MARK)?;
        socket.connect_timeout(&address.into(), deadline.left()?)?;
        Ok(Self { socket, deadline })
    }

    /// `socket`, connected, without the mark, which takes a capability.
    #[cfg(test)]
    pub(crate) fn unmarked(socket: Socket, deadline: Deadline) -> Self {
        Self { socket, deadline }
    }

    /// Has the reads and writes from now on wait until `deadline`.
    pub(crate) fn set_deadline(&mut self, deadline: Deadline) {
        self.deadline = deadline;
    }
}

impl Read for Direct {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        self.deadline.wait(|left| {
            self.socket.set_read_timeout(Some(left))?;
            self.socket.read(buffer)
        })
    }
}

impl Write for Direct {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        self.deadline.wait(|left| {
            self.socket.set_write_timeout(Some(left))?;
            self.socket.write(buffer)
        })
    }

    fn flush(&mut self) -> io::Result<()> {
        self.socket.flush()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn interrupted_wait_goes_on() {
        let mut outcomes = [Err(io::ErrorKind::Interrupted.into()), Ok(7)].into_iter();
        let outcome = Deadline::after(Duration::from_secs(5)).wait(|_| outcomes.next().unwrap());
        assert_eq!(outcome.unwrap(), 7);
    }

    #[test]
    fn deadline_ends_the_waits() {
        let past = Deadline::after(Duration::ZERO);
        let outcome = past.wait(|_| Ok(()));
        assert_eq!(outcome.unwrap_err().kind(), io::ErrorKind::TimedOut);
        let left = past.within(Duration::from_secs(5)).left();
        assert_eq!(left.unwrap_err().kind(), io::ErrorKind::TimedOut);
        let sooner = Deadline::after(Duration::from_secs(60)).within(Duration::from_secs(5));
        assert!(sooner.left().unwrap() <= Duration::from_secs(5));
    }
}
