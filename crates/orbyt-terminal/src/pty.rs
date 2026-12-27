//! Pseudo-terminal allocation, window sizing, and child shell spawning.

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

/// `TERM` value exported to spawned shells (`xterm.js` emulates 256-color xterm).
const TERM: &str = "xterm-256color";

/// Validated terminal grid dimensions in character cells.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Size {
    rows: u16,
    cols: u16,
}

impl Size {
    /// Upper bound on terminal rows and columns accepted from RPC callers.
    const MAX: u16 = 1000;

    /// Constructs a [`Size`] when both `rows` and `cols` lie in `1..=1000`.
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

/// Allocated pseudo-terminal master/slave pair prior to child process spawn.
#[derive(Debug)]
pub(crate) struct Pty {
    /// Non-blocking PTY master retained by the daemon.
    pub(crate) master: OwnedFd,
    slave: OwnedFd,
}

impl Pty {
    /// Allocates and unlocks a new pseudo-terminal initialized to `size`.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if the kernel cannot allocate or configure the PTY.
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

    /// Spawns `command` attached to the PTY slave on `stdin`, `stdout`, and
    /// `stderr`, consuming the slave descriptor and returning `(master, child)`.
    ///
    /// Invoking `/usr/bin/setsid -c` inside `command` acquires the controlling
    /// terminal after `exec`, avoiding `pre_exec` hooks between `fork` and `exec`.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if `command` is empty, duplicating the slave
    /// descriptor fails, or spawning the child process fails.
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

/// Updates the window dimensions on `master`, triggering `SIGWINCH` in the
/// terminal's foreground process group.
///
/// # Errors
///
/// Returns an [`io::Error`] if `tcsetwinsize` fails on `master`.
pub(crate) fn resize(master: impl AsFd, size: Size) -> io::Result<()> {
    let winsize = Winsize {
        ws_row: size.rows,
        ws_col: size.cols,
        ws_xpixel: 0,
        ws_ypixel: 0,
    };
    Ok(termios::tcsetwinsize(master, winsize)?)
}

/// Converts a Unix [`ExitStatus`] into shell status conventions: the exit code,
/// or `128 + signal` when terminated by a signal.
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
