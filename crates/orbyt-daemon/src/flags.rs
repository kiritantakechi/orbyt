//! Common CLI flags shared by every Orbyt daemon and command.

use lexopt::Arg;
use log::LevelFilter;

use crate::logger::Sink;

/// Action requested by a parsed command line.
///
/// Closed: every binary either runs with its parsed settings, prints help, or
/// prints its version.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Request<T> {
    /// Run the daemon or command with its domain-specific `settings` and
    /// common `logging` configuration.
    Serve {
        /// Domain-specific configuration parsed from the binary's own flags.
        settings: T,
        /// Logging destination and verbosity parsed from the common flags.
        logging: Logging,
    },
    /// Print `--help` output and exit 0.
    Help,
    /// Print `--version` output and exit 0.
    Version,
}

/// Logging destination and verbosity selected on the command line.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Logging {
    pub(crate) sink: Sink,
    pub(crate) level: LevelFilter,
}

/// Accumulator for the flags accepted by every Orbyt daemon: `--syslog`,
/// `-v`/`--verbose`, `-h`/`--help`, and `-V`/`--version`.
///
/// # Examples
/// ```
/// use lexopt::Parser;
/// use orbyt_daemon::{Flags, Request};
///
/// let mut parser = Parser::from_args(["--verbose"]);
/// let mut flags = Flags::default();
/// while let Some(arg) = parser.next()? {
///     assert!(flags.take(&arg));
/// }
/// let request = flags.request(|| Ok::<_, &'static str>(42))?;
/// assert!(matches!(request, Request::Serve { settings: 42, .. }));
/// # Ok::<(), Box<dyn std::error::Error>>(())
/// ```
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Hash)]
#[expect(
    clippy::struct_excessive_bools,
    reason = "one boolean field per independent CLI flag"
)]
pub struct Flags {
    syslog: bool,
    verbose: bool,
    help: bool,
    version: bool,
}

impl Flags {
    /// Consumes `arg` if it is one of the common flags and returns `true`;
    /// returns `false` when the argument belongs to the caller's own parser.
    pub fn take(&mut self, arg: &Arg<'_>) -> bool {
        let flag = match arg {
            Arg::Long("syslog") => &mut self.syslog,
            Arg::Short('v') | Arg::Long("verbose") => &mut self.verbose,
            Arg::Short('h') | Arg::Long("help") => &mut self.help,
            Arg::Short('V') | Arg::Long("version") => &mut self.version,
            Arg::Short(_) | Arg::Long(_) | Arg::Value(_) => return false,
        };
        *flag = true;
        true
    }

    /// Resolves the accumulated flags into a [`Request`], evaluating
    /// `settings` only when neither `--help` nor `--version` was requested.
    ///
    /// # Errors
    ///
    /// Propagates any validation error returned by `settings`.
    pub fn request<T, E>(self, settings: impl FnOnce() -> Result<T, E>) -> Result<Request<T>, E> {
        if self.help {
            return Ok(Request::Help);
        }
        if self.version {
            return Ok(Request::Version);
        }
        Ok(Request::Serve {
            settings: settings()?,
            logging: Logging {
                sink: if self.syslog {
                    Sink::Syslog
                } else {
                    Sink::Stderr
                },
                level: if self.verbose {
                    LevelFilter::Debug
                } else {
                    LevelFilter::Info
                },
            },
        })
    }
}

#[cfg(test)]
mod tests {
    use lexopt::Parser;

    use super::*;

    fn request(args: &[&str]) -> Request<()> {
        let mut parser = Parser::from_args(args);
        let mut flags = Flags::default();
        while let Some(arg) = parser.next().unwrap() {
            assert!(flags.take(&arg), "{arg:?} is not a common flag");
        }
        flags.request(|| Ok::<_, ()>(())).unwrap()
    }

    fn logging(args: &[&str]) -> Logging {
        let Request::Serve { logging, .. } = request(args) else {
            panic!("{args:?} did not produce Request::Serve");
        };
        logging
    }

    #[test]
    fn defaults_log_info_to_standard_error() {
        assert_eq!(
            logging(&[]),
            Logging {
                sink: Sink::Stderr,
                level: LevelFilter::Info,
            }
        );
    }

    #[test]
    fn syslog_flag_sets_the_sink() {
        assert_eq!(logging(&["--syslog"]).sink, Sink::Syslog);
    }

    #[test]
    fn verbose_flag_keeps_debug_records() {
        assert_eq!(logging(&["-v"]).level, LevelFilter::Debug);
        assert_eq!(logging(&["--verbose"]).level, LevelFilter::Debug);
    }

    #[test]
    fn help_flag_takes_precedence_over_version_and_settings() {
        assert_eq!(request(&["--help"]), Request::Help);
        assert_eq!(request(&["-V", "-h"]), Request::Help);
    }

    #[test]
    fn version_flag_requests_version_output() {
        assert_eq!(request(&["-V"]), Request::Version);
        assert_eq!(request(&["--version"]), Request::Version);
    }

    #[test]
    fn non_common_flags_are_left_for_the_caller() {
        let mut parser = Parser::from_args(["--socket", "-x", "sh"]);
        let mut flags = Flags::default();
        while let Some(arg) = parser.next().unwrap() {
            assert!(!flags.take(&arg), "{arg:?} unexpectedly consumed");
        }
    }

    #[test]
    fn serve_request_propagates_settings_errors() {
        let flags = Flags::default();
        assert_eq!(flags.request(|| Err::<(), _>("refused")), Err("refused"));
    }
}
