//! Sockets that go direct: every one carries the proxy's bypass mark, which
//! the backends let leave before any rule (config/marks.tsv; proxy-engine
//! D4), so a subscription is fetched whatever the rules say and whether or
//! not a proxy runs. A deadline ends whatever one of them waits for.

use std::{
    io::{self, Read, Write},
    net::SocketAddr,
    time::{Duration, Instant},
};

use socket2::{Domain, Socket, Type};

/// The bypass mark: the backend's own sockets carry it, and wg0's packets.
pub(crate) const BYPASS_MARK: u32 = 0x100;

/// When what is waited for has to be there: each wait takes the time left.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Deadline(Instant);

/// A connected socket with the bypass mark, each of whose reads and writes
/// waits until its deadline at most.
#[derive(Debug)]
pub(crate) struct Direct {
    socket: Socket,
    deadline: Deadline,
}

impl Deadline {
    /// The deadline `time` from now.
    pub(crate) fn after(time: Duration) -> Self {
        Self(Instant::now() + time)
    }

    /// The deadline `time` from now, or this one if it comes sooner.
    pub(crate) fn within(self, time: Duration) -> Self {
        let Self(end) = self;
        let Self(sooner) = Self::after(time);
        Self(end.min(sooner))
    }

    /// The time left.
    ///
    /// # Errors
    ///
    /// When there is none.
    fn left(self) -> io::Result<Duration> {
        let Self(end) = self;
        let left = end.saturating_duration_since(Instant::now());
        // A socket's timeout counts microseconds, and none of them means no
        // timeout.
        if left < Duration::from_micros(1) {
            Err(io::ErrorKind::TimedOut.into())
        } else {
            Ok(left)
        }
    }

    /// What `wait` returns that is no interruption: given the time left, it
    /// is called again after one.
    fn wait<T>(self, mut wait: impl FnMut(Duration) -> io::Result<T>) -> io::Result<T> {
        loop {
            match wait(self.left()?) {
                Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
                // How a socket says that its timeout passed.
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                    return Err(io::ErrorKind::TimedOut.into());
                }
                outcome => return outcome,
            }
        }
    }
}

impl Direct {
    /// A socket of `kind`, connected to `address` before `deadline`, which is
    /// its own until [`Self::set_deadline`] sets another.
    ///
    /// # Errors
    ///
    /// When the socket cannot be made or marked, which takes
    /// `CAP_NET_ADMIN`, or the connection does not open in time.
    pub(crate) fn connect(address: SocketAddr, kind: Type, deadline: Deadline) -> io::Result<Self> {
        let socket = Socket::new(Domain::for_address(address), kind, None)?;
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
