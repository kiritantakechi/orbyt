//! A pseudo-terminal, and the shell started on it.

use std::{
    ffi::OsString,
    io,
    os::{
        fd::{AsFd, OwnedFd},
        unix::process::ExitStatusExt,
    },
    process::{ExitStatus, Stdio},
};

use compio::process::{Child, Command};
use rustix::{
    pty::{self, OpenptFlags},
    termios::{self, Winsize},
};

/// What the shell's terminal says it is: xterm.js speaks xterm's sequences.
const TERM: &str = "xterm-256color";

/// The size of a terminal, in characters.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Size {
    rows: u16,
    cols: u16,
}

impl Size {
    /// The most rows or columns a terminal has.
    const MAX: u16 = 1000;

    /// The size of `rows` and `cols`, when each is 1 to 1000.
    pub(crate) fn new(rows: i64, cols: i64) -> Option<Self> {
        let fits = |count: i64| {
            u16::try_from(count)
                .ok()
                .filter(|count| (1..=Self::MAX).contains(count))
        };
        Some(Self {
            rows: fits(rows)?,
            cols: fits(cols)?,
        })
    }
}

/// A pseudo-terminal's two ends: the master this daemon reads and writes,
/// nonblocking, and the slave the shell gets as its terminal.
#[derive(Debug)]
pub(crate) struct Pty {
    /// The end this daemon keeps.
    pub(crate) master: OwnedFd,
    slave: OwnedFd,
}

impl Pty {
    /// Opens a pseudo-terminal of `size`.
    ///
    /// # Errors
    ///
    /// When the kernel has no pseudo-terminal to give.
    pub(crate) fn open(size: Size) -> io::Result<Self> {
        let flags = OpenptFlags::RDWR | OpenptFlags::NOCTTY | OpenptFlags::CLOEXEC;
        let master = pty::openpt(flags)?;
        pty::grantpt(&master)?;
        pty::unlockpt(&master)?;
        let slave = pty::ioctl_tiocgptpeer(&master, flags)?;
        resize(&master, size)?;
        rustix::io::ioctl_fionbio(&master, true)?;
        Ok(Self { master, slave })
    }

    /// Starts `command` with the slave as its standard streams, and gives
    /// back the master. `command` makes the slave its controlling terminal
    /// itself (`setsid -c`), so nothing runs between fork and exec.
    ///
    /// # Errors
    ///
    /// When `command` is empty or cannot be started.
    pub(crate) fn spawn(self, command: &[OsString]) -> io::Result<(OwnedFd, Child)> {
        let (program, args) = command
            .split_first()
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "no command to start"))?;
        let mut shell = Command::new(program);
        shell.args(args).env("TERM", TERM);
        let Ok(_) = shell.stdin(Stdio::from(self.slave.try_clone()?));
        let Ok(_) = shell.stdout(Stdio::from(self.slave.try_clone()?));
        let Ok(_) = shell.stderr(Stdio::from(self.slave));
        let child = shell.spawn()?;
        Ok((self.master, child))
    }
}

/// Sets the size of the terminal whose master is `master`; the kernel tells
/// its foreground processes with SIGWINCH.
///
/// # Errors
///
/// When `master` is not a terminal's.
pub(crate) fn resize(master: impl AsFd, size: Size) -> io::Result<()> {
    let winsize = Winsize {
        ws_row: size.rows,
        ws_col: size.cols,
        ws_xpixel: 0,
        ws_ypixel: 0,
    };
    Ok(termios::tcsetwinsize(master, winsize)?)
}

/// The status a shell reports for `status`: its exit code, or 128 and the
/// signal that killed it.
pub(crate) fn exit_code(status: ExitStatus) -> i32 {
    status
        .code()
        .or_else(|| status.signal().map(|signal| 128 + signal))
        .unwrap_or(-1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn size_within_bounds_is_taken() {
        assert_eq!(Size::new(24, 80), Some(Size { rows: 24, cols: 80 }));
        assert_eq!(
            Size::new(1000, 1),
            Some(Size {
                rows: 1000,
                cols: 1
            })
        );
    }

    #[test]
    fn size_out_of_bounds_is_refused() {
        assert_eq!(Size::new(0, 80), None);
        assert_eq!(Size::new(24, 1001), None);
        assert_eq!(Size::new(-1, 80), None);
        assert_eq!(Size::new(1 << 40, 80), None);
    }

    #[test]
    fn signal_reads_as_128_and_its_number() {
        assert_eq!(exit_code(ExitStatus::from_raw(9)), 137);
        assert_eq!(exit_code(ExitStatus::from_raw(3 << 8)), 3);
    }
}
