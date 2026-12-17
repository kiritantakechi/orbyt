//! The one logger a daemon installs: one line per record, to the system log
//! or to standard error.

use std::{
    io::{self, Write as _},
    os::unix::net::UnixDatagram,
    path::Path,
    process,
};

use log::{Level, LevelFilter, Log, Metadata, Record};

use crate::flags::Logging;

/// The socket syslog(3) writes to, which logd reads on OpenWrt.
const SYSLOG_SOCKET: &str = "/dev/log";

/// The syslog facility of a daemon (`LOG_DAEMON`), shifted into place.
const FACILITY_DAEMON: u8 = 3 << 3;

/// What a send fails with once the logd its socket was connected to is gone,
/// as syslog(3) tells it.
const GONE: [io::ErrorKind; 4] = [
    io::ErrorKind::ConnectionRefused,
    io::ErrorKind::ConnectionReset,
    io::ErrorKind::NotConnected,
    io::ErrorKind::BrokenPipe,
];

/// Where a daemon's records go.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Sink {
    /// The system log, each record at its own priority, as `logread` shows
    /// it. The init script asks for it.
    Syslog,
    /// Standard error, for a daemon run by hand or by a test.
    Stderr,
}

/// Why the logger could not be installed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum InstallError {
    /// The system log's socket refused the connection.
    #[error("cannot reach the system log at {SYSLOG_SOCKET}")]
    Syslog(#[source] io::Error),
    /// Another logger was installed first.
    #[error("a logger is already installed")]
    Installed(#[source] log::SetLoggerError),
}

fn connect_syslog(path: &Path) -> io::Result<UnixDatagram> {
    let socket = UnixDatagram::unbound()?;
    socket.connect(path)?;
    // A logd that falls behind drops this daemon's records rather than
    // stopping the daemon.
    socket.set_nonblocking(true)?;
    Ok(socket)
}

/// Sends `line` through `socket`, which was connected to the system log's
/// socket at `path`. A logd that was restarted reads a new socket there: the
/// record that finds the old one gone connects to the new one and is sent
/// again, as syslog(3) does, so the daemon's later records are not lost.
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

/// The process's logger.
#[derive(Debug)]
pub(crate) struct Logger {
    ident: &'static str,
    pid: u32,
    level: LevelFilter,
    target: Target,
}

impl Logger {
    /// Installs the process's logger: `ident` names the daemon in every
    /// record, and `logging` says where records go and which are kept.
    ///
    /// # Errors
    ///
    /// [`InstallError::Syslog`] when the records go to the system log and
    /// its socket cannot be reached; [`InstallError::Installed`] when this is
    /// not the first logger of the process.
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
        // A record the log cannot take is lost: there is nowhere left to
        // report that, and the daemon must go on serving.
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

/// A record as syslog(3) sends it, without the timestamp logd adds.
fn syslog_line(ident: &str, pid: u32, level: Level, message: &std::fmt::Arguments<'_>) -> String {
    format!(
        "<{}>{ident}[{pid}]: {message}",
        FACILITY_DAEMON | severity(level)
    )
}

/// A record as a person reads it on a terminal: one line, written at once.
fn stderr_line(ident: &str, level: Level, message: &std::fmt::Arguments<'_>) -> String {
    format!(
        "{ident}: {}: {message}\n",
        level.as_str().to_ascii_lowercase()
    )
}

/// The syslog severity of a level: err, warning, info, debug.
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
    use super::*;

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
        let path = std::env::temp_dir().join(format!("orbyt-daemon-logger-{}", process::id()));
        let logd = UnixDatagram::bind(&path).unwrap();
        let socket = connect_syslog(&path).unwrap();
        let mut record = [0; 16];

        send_syslog(&socket, &path, b"before").unwrap();
        let length = logd.recv(&mut record).unwrap();
        assert_eq!(record.get(..length), Some(b"before".as_slice()));

        drop(logd);
        std::fs::remove_file(&path).unwrap();
        let logd = UnixDatagram::bind(&path).unwrap();

        send_syslog(&socket, &path, b"after").unwrap();
        let length = logd.recv(&mut record).unwrap();
        assert_eq!(record.get(..length), Some(b"after".as_slice()));

        std::fs::remove_file(&path).unwrap();
    }
}
