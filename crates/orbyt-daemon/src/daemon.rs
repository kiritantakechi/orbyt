//! Process entry points mapping CLI requests and execution outcomes to exit codes.

use std::{
    error::Error,
    fmt::Display,
    io::{self, Write},
    iter,
    process::ExitCode,
};

use compio::runtime::Runtime;

use crate::{
    flags::Request,
    logger::{InstallError, Logger},
    report::ErrorExt as _,
};

/// Metadata identifying a daemon or CLI command: its program name, version
/// string, and `--help` text.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Daemon {
    name: &'static str,
    version: &'static str,
    help: &'static str,
}

/// Process exit codes shared by all Orbyt daemons and commands.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Exit {
    /// Completed normally, printed help/version, or stopped on a signal.
    Done = 0,
    /// Failed during startup or execution after argument validation.
    Failed = 1,
    /// Rejected invalid command-line arguments.
    Usage = 2,
}

impl From<Exit> for ExitCode {
    fn from(exit: Exit) -> Self {
        Self::from(exit as u8)
    }
}

/// Top-level execution failure after command-line parsing succeeded.
#[derive(Debug, thiserror::Error)]
enum Failure<E> {
    #[error("cannot start the logger")]
    Logger(#[from] InstallError),
    #[error("cannot start the runtime")]
    Runtime(#[source] io::Error),
    #[error("cannot write to standard output")]
    Stdout(#[source] io::Error),
    #[error(transparent)]
    Work(E),
}

impl Daemon {
    /// Creates metadata for the binary `name` at `version` with `--help`
    /// text `help`.
    #[must_use]
    pub const fn new(name: &'static str, version: &'static str, help: &'static str) -> Self {
        Self {
            name,
            version,
            help,
        }
    }

    /// Executes an asynchronous daemon from a parsed command-line `request`.
    ///
    /// Prints `--help` or `--version` when requested; otherwise installs the
    /// process logger, starts a `compio` runtime, and runs `serve` to
    /// completion. Returns exit status `0` on success, `1` on runtime failure
    /// (reporting the full error cause chain), or `2` on usage errors.
    pub fn main<T, U: Display, E: Error + 'static>(
        self,
        request: Result<Request<T>, U>,
        serve: impl AsyncFnOnce(T) -> Result<(), E>,
    ) -> ExitCode {
        self.answer(request, |settings| {
            let runtime = Runtime::new().map_err(Failure::Runtime)?;
            runtime.block_on(serve(settings)).map_err(Failure::Work)
        })
    }

    /// Executes a synchronous CLI command using the same flag, logging, and
    /// exit-code conventions as [`Self::main`], without starting an async
    /// runtime on the calling thread.
    pub fn command<T, U: Display, E: Error + 'static>(
        self,
        request: Result<Request<T>, U>,
        work: impl FnOnce(T) -> Result<(), E>,
    ) -> ExitCode {
        self.answer(request, |settings| work(settings).map_err(Failure::Work))
    }

    fn answer<T, U: Display, E: Error + 'static>(
        self,
        request: Result<Request<T>, U>,
        work: impl FnOnce(T) -> Result<(), Failure<E>>,
    ) -> ExitCode {
        let request = match request {
            Ok(request) => request,
            Err(error) => {
                let Self { name, .. } = self;
                // Best effort: stderr may already be closed, and the exit code
                // still reports the usage error.
                let _ = writeln!(io::stderr().lock(), "{name}: {error}\nTry '{name} --help'.");
                return Exit::Usage.into();
            }
        };
        match self.run(request, work) {
            Ok(()) => Exit::Done.into(),
            Err(failure @ (Failure::Logger(_) | Failure::Stdout(_))) => {
                // No process logger is installed on these paths, so write the
                // error chain directly to stderr.
                report_stderr(&mut io::stderr().lock(), self.name, &failure);
                Exit::Failed.into()
            }
            Err(failure @ (Failure::Runtime(_) | Failure::Work(_))) => {
                failure.report();
                Exit::Failed.into()
            }
        }
    }

    fn run<T, E: Error + 'static>(
        self,
        request: Request<T>,
        work: impl FnOnce(T) -> Result<(), Failure<E>>,
    ) -> Result<(), Failure<E>> {
        match request {
            Request::Help => print(self.help),
            Request::Version => print(&format!("{} {}\n", self.name, self.version)),
            Request::Serve { settings, logging } => {
                Logger::install(self.name, logging)?;
                work(settings)
            }
        }
    }
}

/// Writes `text` to standard output and flushes it, treating a closed reader
/// pipe (`EPIPE`) as normal completion.
fn print<E>(text: &str) -> Result<(), Failure<E>> {
    write_stdout(&mut io::stdout().lock(), text).map_err(Failure::Stdout)
}

fn write_stdout(out: &mut impl Write, text: &str) -> io::Result<()> {
    match out.write_all(text.as_bytes()).and_then(|()| out.flush()) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == io::ErrorKind::BrokenPipe => Ok(()),
        Err(error) => Err(error),
    }
}

/// Formats `error` and its `source()` chain directly to `stderr` when no
/// `log` logger has been installed yet.
fn report_stderr(stderr: &mut impl Write, ident: &str, error: &(dyn Error + 'static)) {
    let _ = writeln!(stderr, "{ident}: error: {error}");
    for cause in iter::successors(error.source(), |&cause| cause.source()) {
        let _ = writeln!(stderr, "{ident}: error: caused by: {cause}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct BrokenPipeWriter;

    impl Write for BrokenPipeWriter {
        fn write(&mut self, _: &[u8]) -> io::Result<usize> {
            Err(io::ErrorKind::BrokenPipe.into())
        }

        fn flush(&mut self) -> io::Result<()> {
            Err(io::ErrorKind::BrokenPipe.into())
        }
    }

    #[test]
    fn exit_codes_are_the_documented_ones() {
        assert_eq!(ExitCode::from(Exit::Done), ExitCode::SUCCESS);
        assert_eq!(ExitCode::from(Exit::Failed), ExitCode::FAILURE);
        assert_eq!(ExitCode::from(Exit::Usage), ExitCode::from(2));
    }

    #[test]
    fn usage_error_exits_with_code_two() {
        let daemon = Daemon::new("orbyt-test", "0.1.0", "help\n");
        let status = daemon.command(Err::<Request<()>, _>("bad flag"), |()| {
            Ok::<(), io::Error>(())
        });
        assert_eq!(status, ExitCode::from(2));
    }

    #[test]
    fn broken_pipe_on_stdout_succeeds_cleanly() {
        assert!(write_stdout(&mut BrokenPipeWriter, "help\n").is_ok());
    }

    #[test]
    fn pre_logger_failure_writes_full_cause_chain_to_stderr() {
        let root = io::Error::new(io::ErrorKind::NotFound, "socket missing");
        let failure: Failure<io::Error> = InstallError::Syslog(root).into();
        let mut stderr = Vec::new();
        report_stderr(&mut stderr, "orbyt-test", &failure);
        assert_eq!(
            String::from_utf8(stderr).unwrap(),
            "orbyt-test: error: cannot start the logger\n\
             orbyt-test: error: caused by: cannot reach the system log at /dev/log\n\
             orbyt-test: error: caused by: socket missing\n"
        );
    }
}
