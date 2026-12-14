//! The command line: flags first, then the command each terminal starts.

use std::{ffi::OsString, path::PathBuf};

use lexopt::{Arg, Parser};
use log::LevelFilter;
use orbyt_daemon::Sink;

use crate::server::Config;

/// ubusd's socket on OpenWrt.
const SOCKET: &str = "/var/run/ubus/ubus.sock";

/// What `--help` prints.
pub(crate) const HELP: &str = "\
orbyt-terminal: shells on pseudo-terminals, served as the ubus object
orbyt.terminal for LuCI's terminal page.

Usage: orbyt-terminal [OPTIONS] [--] COMMAND [ARG]...

COMMAND starts in each terminal with the terminal as its standard streams,
and makes it its controlling terminal itself, as `setsid -c` does.

Options:
      --socket PATH  ubusd's socket [default: /var/run/ubus/ubus.sock]
      --syslog       log to the system log, not to standard error
  -v, --verbose      log debug records too
  -h, --help         print this help
  -V, --version      print the version

Exit status: 0 once stopped by SIGTERM or SIGINT, 1 on a failure,
2 on a usage error.

Example: orbyt-terminal --syslog -- /usr/bin/setsid -c /bin/login -f root
";

/// What the command line asks for.
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Request {
    /// Serve terminals.
    Serve(HiArgs),
    /// Print the help.
    Help,
    /// Print the version.
    Version,
}

/// The arguments as parsed: one field per flag.
#[derive(Debug, Default)]
#[expect(
    clippy::struct_excessive_bools,
    reason = "one field per flag, as the parsed arguments are"
)]
struct LowArgs {
    socket: Option<PathBuf>,
    syslog: bool,
    verbose: bool,
    help: bool,
    version: bool,
    command: Vec<OsString>,
}

/// The arguments resolved into what the daemon does.
#[derive(Debug, PartialEq, Eq)]
pub(crate) struct HiArgs {
    /// What is served.
    pub(crate) config: Config,
    /// Where records go.
    pub(crate) sink: Sink,
    /// Which records are kept.
    pub(crate) level: LevelFilter,
}

/// Why the command line is wrong.
#[derive(Debug, thiserror::Error)]
pub(crate) enum UsageError {
    /// A flag is unknown or lacks its value.
    #[error(transparent)]
    Flag(#[from] lexopt::Error),
    /// No command follows the flags.
    #[error("no command to start in a terminal")]
    NoCommand,
}

/// Reads `args`, which follow the program's name.
///
/// # Errors
///
/// When a flag is unknown or lacks its value, or no command follows them.
pub(crate) fn parse(args: impl IntoIterator<Item = OsString>) -> Result<Request, UsageError> {
    let low = LowArgs::parse(Parser::from_args(args))?;
    if low.help {
        return Ok(Request::Help);
    }
    if low.version {
        return Ok(Request::Version);
    }
    if low.command.is_empty() {
        return Err(UsageError::NoCommand);
    }
    Ok(Request::Serve(HiArgs {
        config: Config {
            socket: low.socket.unwrap_or_else(|| PathBuf::from(SOCKET)),
            command: low.command,
        },
        sink: if low.syslog {
            Sink::Syslog
        } else {
            Sink::Stderr
        },
        level: if low.verbose {
            LevelFilter::Debug
        } else {
            LevelFilter::Info
        },
    }))
}

impl LowArgs {
    fn parse(mut parser: Parser) -> Result<Self, lexopt::Error> {
        let mut low = Self::default();
        while let Some(arg) = parser.next()? {
            match arg {
                Arg::Long("socket") => low.socket = Some(parser.value()?.into()),
                Arg::Long("syslog") => low.syslog = true,
                Arg::Short('v') | Arg::Long("verbose") => low.verbose = true,
                Arg::Short('h') | Arg::Long("help") => low.help = true,
                Arg::Short('V') | Arg::Long("version") => low.version = true,
                Arg::Value(program) => {
                    // The command's own flags are its own.
                    low.command.push(program);
                    low.command.extend(parser.raw_args()?);
                }
                Arg::Short(_) | Arg::Long(_) => return Err(arg.unexpected()),
            }
        }
        Ok(low)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse_str(args: &[&str]) -> Result<Request, UsageError> {
        parse(args.iter().map(OsString::from))
    }

    fn serve(args: &[&str]) -> HiArgs {
        let Request::Serve(hi) = parse_str(args).unwrap() else {
            panic!("{args:?} asks for no daemon");
        };
        hi
    }

    #[test]
    fn command_keeps_its_own_flags() {
        let hi = serve(&["--", "/usr/bin/setsid", "-c", "/bin/login", "-f", "root"]);
        assert_eq!(
            hi.config.command,
            ["/usr/bin/setsid", "-c", "/bin/login", "-f", "root"]
        );
    }

    #[test]
    fn command_without_a_separator_is_taken() {
        assert_eq!(serve(&["sh", "-l"]).config.command, ["sh", "-l"]);
    }

    #[test]
    fn defaults_are_openwrt_s() {
        let hi = serve(&["sh"]);
        assert_eq!(hi.config.socket, PathBuf::from(SOCKET));
        assert_eq!(hi.sink, Sink::Stderr);
        assert_eq!(hi.level, LevelFilter::Info);
    }

    #[test]
    fn socket_flag_sets_the_socket() {
        assert_eq!(
            serve(&["--socket", "/tmp/u.sock", "sh"]).config.socket,
            PathBuf::from("/tmp/u.sock")
        );
    }

    #[test]
    fn syslog_flag_sets_the_sink() {
        assert_eq!(serve(&["--syslog", "sh"]).sink, Sink::Syslog);
    }

    #[test]
    fn verbose_flag_keeps_debug_records() {
        assert_eq!(serve(&["-v", "sh"]).level, LevelFilter::Debug);
        assert_eq!(serve(&["--verbose", "sh"]).level, LevelFilter::Debug);
    }

    #[test]
    fn help_flag_asks_for_help() {
        assert_eq!(parse_str(&["--help"]).unwrap(), Request::Help);
        assert_eq!(parse_str(&["-h", "sh"]).unwrap(), Request::Help);
    }

    #[test]
    fn version_flag_asks_for_the_version() {
        assert_eq!(parse_str(&["-V"]).unwrap(), Request::Version);
    }

    #[test]
    fn missing_command_is_a_usage_error() {
        assert!(matches!(
            parse_str(&["--syslog"]),
            Err(UsageError::NoCommand)
        ));
    }

    #[test]
    fn unknown_flag_is_a_usage_error() {
        assert!(matches!(
            parse_str(&["--nope", "sh"]),
            Err(UsageError::Flag(_))
        ));
    }
}
