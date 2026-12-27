//! Process logger writing single-line records to OpenWrt's `logd` (`/dev/log`)
//! or to standard error.

use std::{
    io::{self, Write as _},
    os::unix::net::UnixDatagram,
    path::Path,
    process,
};

use log::{Level, LevelFilter, Log, Metadata, Record};

use crate::flags::Logging;

/// Unix domain datagram socket read by `logd` (`syslog(3)`).
const SYSLOG_SOCKET: &str = "/dev/log";

/// Syslog facility code for system daemons (`LOG_DAEMON`), pre-shifted.
const FACILITY_DAEMON: u8 = 3 << 3;

/// Socket error kinds indicating that `logd` restarted and rebound `/dev/log`.
const GONE: [io::ErrorKind; 4] = [
    io::ErrorKind::ConnectionRefused,
    io::ErrorKind::ConnectionReset,
    io::ErrorKind::NotConnected,
    io::ErrorKind::BrokenPipe,
];

/// Output destination for log records.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) enum Sink {
    /// System log socket (`/dev/log`) with RFC 3164 priority prefixes, used
    /// under `procd` init scripts.
    Syslog,
    /// Standard error stream, used for interactive CLI runs and tests.
    Stderr,
}

/// Reason installing the process logger failed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum InstallError {
    /// Connecting to `/dev/log` failed.
    #[error("cannot reach the system log at {SYSLOG_SOCKET}")]
    Syslog(#[source] io::Error),
    /// A global `log` logger was already registered in this process.
    #[error("a logger is already installed")]
    Installed(#[source] log::SetLoggerError),
}

fn connect_syslog(path: &Path) -> io::Result<UnixDatagram> {
    let socket = UnixDatagram::unbound()?;
    socket.connect(path)?;
    // Non-blocking mode drops log records if logd stalls rather than blocking
    // the daemon's event loop.
    socket.set_nonblocking(true)?;
    Ok(socket)
}

/// Sends `line` to `socket` connected to `path`, reconnecting once if `logd`
/// restarted and replaced the socket file.
fn send_syslog(socket: &UnixDatagram, path: &Path, line: &[u8]) -> io::Result<()> {
    socket
        .send(line)
        .or_else(|error| {
            if GONE.contains(&error.kind()) {
                socket.connect(path).and_then(|()| socket.send(line))
            } else {
                Err(error)
            }
        })
        .map(drop)
}

#[derive(Debug)]
enum Target {
    Syslog(UnixDatagram),
    Stderr,
}

/// Global logger installed for the lifetime of the process.
#[derive(Debug)]
pub(crate) struct Logger {
    ident: &'static str,
    pid: u32,
    level: LevelFilter,
    target: Target,
}

impl Logger {
    /// Installs the global logger for `ident` with `logging`.
    ///
    /// # Errors
    ///
    /// Returns [`InstallError::Syslog`] if `logging` selects syslog and
    /// `/dev/log` cannot be connected, or [`InstallError::Installed`] if a
    /// global logger is already set.
    pub(crate) fn install(ident: &'static str, logging: Logging) -> Result<(), InstallError> {
        let Logging { sink, level } = logging;
        let target = match sink {
            Sink::Syslog => Target::Syslog(
                connect_syslog(Path::new(SYSLOG_SOCKET)).map_err(InstallError::Syslog)?,
            ),
            Sink::Stderr => Target::Stderr,
        };
        let logger = Self {
            ident,
            pid: process::id(),
            level,
            target,
        };
        log::set_boxed_logger(Box::new(logger)).map_err(InstallError::Installed)?;
        log::set_max_level(level);
        Ok(())
    }
}

impl Log for Logger {
    fn enabled(&self, metadata: &Metadata<'_>) -> bool {
        metadata.level() <= self.level
    }

    fn log(&self, record: &Record<'_>) {
        if !self.enabled(record.metadata()) {
            return;
        }
        // Best effort: if the log sink is unavailable or full, there is no
        // fallback channel and the daemon must keep serving.
        let _lost = match &self.target {
            Target::Syslog(socket) => send_syslog(
                socket,
                Path::new(SYSLOG_SOCKET),
                syslog_line(self.ident, self.pid, record.level(), record.args()).as_bytes(),
            ),
            Target::Stderr => io::stderr()
                .lock()
                .write_all(stderr_line(self.ident, record.level(), record.args()).as_bytes()),
        };
    }

    fn flush(&self) {}
}

/// Formats a syslog datagram payload without a timestamp (`logd` timestamps on receipt).
fn syslog_line(ident: &str, pid: u32, level: Level, message: &std::fmt::Arguments<'_>) -> String {
    format!(
        "<{}>{ident}[{pid}]: {message}",
        FACILITY_DAEMON | severity(level)
    )
}

/// Formats a single-line human-readable record for standard error.
fn stderr_line(ident: &str, level: Level, message: &std::fmt::Arguments<'_>) -> String {
    format!(
        "{ident}: {}: {message}\n",
        level.as_str().to_ascii_lowercase()
    )
}

/// Maps `log::Level` to its RFC 5424 / `syslog(3)` severity code.
fn severity(level: Level) -> u8 {
    match level {
        Level::Error => 3,
        Level::Warn => 4,
        Level::Info => 6,
        Level::Debug | Level::Trace => 7,
    }
}

#[cfg(test)]
mod tests {
    use std::{
        fs,
        path::PathBuf,
        sync::atomic::{AtomicU32, Ordering},
    };

    use super::*;

    struct TempSocket(PathBuf);

    impl TempSocket {
        fn new(label: &str) -> Self {
            static NEXT: AtomicU32 = AtomicU32::new(0);
            let id = NEXT.fetch_add(1, Ordering::Relaxed);
            let path = std::env::temp_dir().join(format!(
                "orbyt-daemon-logger-{label}-{}-{id}",
                process::id()
            ));
            let _ = fs::remove_file(&path);
            Self(path)
        }
    }

    impl Drop for TempSocket {
        fn drop(&mut self) {
            let _ = fs::remove_file(&self.0);
        }
    }

    #[test]
    fn syslog_line_carries_the_priority_of_a_daemon() {
        let line = syslog_line("orbyt-x", 42, Level::Warn, &format_args!("disk {}", "full"));
        assert_eq!(line, "<28>orbyt-x[42]: disk full");
    }

    #[test]
    fn stderr_line_is_one_line() {
        let line = stderr_line("orbyt-x", Level::Error, &format_args!("gone"));
        assert_eq!(line, "orbyt-x: error: gone\n");
    }

    #[test]
    fn a_record_after_logd_restarted_reaches_its_new_socket() {
        let path = TempSocket::new("restart");
        let logd = UnixDatagram::bind(&path.0).unwrap();
        let socket = connect_syslog(&path.0).unwrap();
        let mut record = [0; 16];

        send_syslog(&socket, &path.0, b"before").unwrap();
        let length = logd.recv(&mut record).unwrap();
        assert_eq!(record.get(..length), Some(b"before".as_slice()));

        drop(logd);
        fs::remove_file(&path.0).unwrap();
        let logd = UnixDatagram::bind(&path.0).unwrap();

        send_syslog(&socket, &path.0, b"after").unwrap();
        let length = logd.recv(&mut record).unwrap();
        assert_eq!(record.get(..length), Some(b"after".as_slice()));
    }
}
