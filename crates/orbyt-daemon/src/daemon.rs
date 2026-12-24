//! A program's run, from its command line to its exit status.

use std::{
    error::Error,
    fmt::Display,
    io::{self, Write as _},
    process::ExitCode,
};

use compio::runtime::Runtime;

use crate::{
    flags::Request,
    logger::{InstallError, Logger},
    report::ErrorExt as _,
};

/// A daemon, or a command that logs as one does: the name its records and
/// messages carry, its version, and the help its `--help` prints.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Daemon {
    name: &'static str,
    version: &'static str,
    help: &'static str,
}

/// How a run ends. Closed: the three statuses the daemons document.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Exit {
    /// The program did its work, served until it was stopped, or printed what
    /// it was asked.
    Done = 0,
    /// The program failed, and logged why.
    Failed = 1,
    /// The arguments were wrong, and the program said why.
    Usage = 2,
}

impl From<Exit> for ExitCode {
    fn from(exit: Exit) -> Self {
        Self::from(exit as u8)
    }
}

/// Why a run failed once its command line was read.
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
    /// The daemon called `name`, at `version`, whose `--help` prints
    /// `help`.
    #[must_use]
    pub const fn new(name: &'static str, version: &'static str, help: &'static str) -> Self {
        Self {
            name,
            version,
            help,
        }
    }

    /// Runs the daemon on what its command line asks for: prints the help or
    /// the version, or installs the logger and runs `serve` on the settings,
    /// on a compio runtime, until it returns.
    ///
    /// The status is 0 when that ends well, 1 when it fails, each cause of
    /// the failure logged, and 2 when the command line was refused, why
    /// printed on standard error.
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

    /// Runs a command as [`Self::main`] runs a daemon, `work` with blocking
    /// calls on the calling thread: no runtime is started, whose `io_uring`
    /// would interrupt them.
    pub fn command<T, U: Display, E: Error + 'static>(
        self,
        request: Result<Request<T>, U>,
        work: impl FnOnce(T) -> Result<(), E>,
    ) -> ExitCode {
        self.answer(request, |settings| work(settings).map_err(Failure::Work))
    }

    /// The status of a run that does `work` when `request` asks for it.
    fn answer<T, U: Display, E: Error + 'static>(
        self,
        request: Result<Request<T>, U>,
        work: impl FnOnce(T) -> Result<(), Failure<E>>,
    ) -> ExitCode {
        let request = match request {
            Ok(request) => request,
            Err(error) => {
                let Self { name, .. } = self;
                eprintln!("{name}: {error}\nTry '{name} --help'.");
                return Exit::Usage.into();
            }
        };
        match self.run(request, work) {
            Ok(()) => Exit::Done.into(),
            Err(failure) => {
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

/// Writes `text` to standard output, and flushes it.
fn print<E>(text: &str) -> Result<(), Failure<E>> {
    let mut stdout = io::stdout().lock();
    stdout
        .write_all(text.as_bytes())
        .and_then(|()| stdout.flush())
        .map_err(Failure::Stdout)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exit_codes_are_the_documented_ones() {
        assert_eq!(ExitCode::from(Exit::Done), ExitCode::SUCCESS);
        assert_eq!(ExitCode::from(Exit::Failed), ExitCode::FAILURE);
        assert_eq!(ExitCode::from(Exit::Usage), ExitCode::from(2));
    }
}
