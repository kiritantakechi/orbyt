//! The flags every daemon takes, and what a daemon's command line asks for.

use lexopt::Arg;
use log::LevelFilter;

use crate::logger::Sink;

/// What a daemon's command line asks for. Closed: a daemon serves, or prints
/// its help or its version.
#[derive(Debug, PartialEq, Eq)]
pub enum Request<T> {
    /// Serve with the daemon's own settings.
    Serve {
        /// What the daemon's own flags set.
        settings: T,
        /// What the flags every daemon takes set.
        logging: Logging,
    },
    /// Print the help.
    Help,
    /// Print the version.
    Version,
}

/// Where a daemon's records go, and which are kept.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Logging {
    pub(crate) sink: Sink,
    pub(crate) level: LevelFilter,
}

/// The flags every daemon takes, as a command line gives them: `--syslog`,
/// `-v` or `--verbose`, `-h` or `--help`, `-V` or `--version`.
#[derive(Debug, Default)]
#[expect(
    clippy::struct_excessive_bools,
    reason = "one field per flag, as the parsed arguments are"
)]
pub struct Flags {
    syslog: bool,
    verbose: bool,
    help: bool,
    version: bool,
}

impl Flags {
    /// Takes `arg` when it is one of these flags, and says whether it was;
    /// any other is the daemon's own.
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

    /// What the command line asks for: the help or the version when a flag
    /// asks for either, and to serve with what `settings` makes of the
    /// daemon's own flags otherwise.
    ///
    /// # Errors
    ///
    /// When `settings` refuses the daemon's own flags.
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

    /// What `args` ask for, the daemon's own settings being `()`.
    fn request(args: &[&str]) -> Request<()> {
        let mut parser = Parser::from_args(args);
        let mut flags = Flags::default();
        while let Some(arg) = parser.next().unwrap() {
            assert!(flags.take(&arg), "{arg:?} is no common flag");
        }
        flags.request(|| Ok::<_, ()>(())).unwrap()
    }

    fn logging(args: &[&str]) -> Logging {
        let Request::Serve { logging, .. } = request(args) else {
            panic!("{args:?} asks for no daemon");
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
    fn help_flag_asks_for_help_before_anything_else() {
        assert_eq!(request(&["--help"]), Request::Help);
        assert_eq!(request(&["-V", "-h"]), Request::Help);
    }

    #[test]
    fn version_flag_asks_for_the_version() {
        assert_eq!(request(&["-V"]), Request::Version);
        assert_eq!(request(&["--version"]), Request::Version);
    }

    #[test]
    fn other_flags_are_the_daemon_s() {
        let mut parser = Parser::from_args(["--socket", "-x", "sh"]);
        let mut flags = Flags::default();
        while let Some(arg) = parser.next().unwrap() {
            assert!(!flags.take(&arg), "{arg:?} taken");
        }
    }

    #[test]
    fn request_to_serve_takes_the_daemon_s_settings() {
        let flags = Flags::default();
        assert_eq!(flags.request(|| Err::<(), _>("refused")), Err("refused"));
    }
}
