//! Command-line argument parsing for `orbyt-terminal`.

use std::{ffi::OsString, path::PathBuf};

use lexopt::{Arg, Parser};
use orbyt_daemon::{Flags, Request};

use crate::server::Config;

/// Default OpenWrt `ubusd` Unix domain socket path.
const SOCKET: &str = "/var/run/ubus/ubus.sock";

/// Text printed for `--help`.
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

/// Unvalidated flags collected before checking required positional arguments.
#[derive(Debug, Default)]
struct LowArgs {
    flags: Flags,
    socket: Option<PathBuf>,
    command: Vec<OsString>,
}

/// Command-line validation failure.
#[derive(Debug, thiserror::Error)]
pub(crate) enum UsageError {
    /// Unknown flag or missing flag value.
    #[error(transparent)]
    Flag(#[from] lexopt::Error),
    /// Missing shell command after options.
    #[error("no command to start in a terminal")]
    NoCommand,
}

/// Parses `args` (excluding `argv[0]`) into a [`Request`].
///
/// # Errors
///
/// Returns [`UsageError`] when a flag is unknown, lacks its value, or no
/// command is given.
pub(crate) fn parse(
    args: impl IntoIterator<Item = OsString>,
) -> Result<Request<Config>, UsageError> {
    let low = LowArgs::parse(Parser::from_args(args))?;
    low.flags.request(|| {
        if low.command.is_empty() {
            return Err(UsageError::NoCommand);
        }
        Ok(Config {
            socket: low.socket.unwrap_or_else(|| PathBuf::from(SOCKET)),
            command: low.command,
        })
    })
}

impl LowArgs {
    fn parse(mut parser: Parser) -> Result<Self, lexopt::Error> {
        let mut low = Self::default();
        while let Some(arg) = parser.next()? {
            if low.flags.take(&arg) {
                continue;
            }
            match arg {
                Arg::Long("socket") => low.socket = Some(parser.value()?.into()),
                Arg::Value(program) => {
                    // Preserve all arguments following the command verbatim.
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

    fn parse_str(args: &[&str]) -> Result<Request<Config>, UsageError> {
        parse(args.iter().map(OsString::from))
    }

    fn config(args: &[&str]) -> Config {
        let Request::Serve { settings, .. } = parse_str(args).unwrap() else {
            panic!("{args:?} did not produce Request::Serve");
        };
        settings
    }

    #[test]
    fn command_keeps_its_own_flags() {
        let config = config(&["--", "/usr/bin/setsid", "-c", "/bin/login", "-f", "root"]);
        assert_eq!(
            config.command,
            ["/usr/bin/setsid", "-c", "/bin/login", "-f", "root"]
        );
    }

    #[test]
    fn command_without_a_separator_is_taken() {
        assert_eq!(config(&["sh", "-l"]).command, ["sh", "-l"]);
    }

    #[test]
    fn socket_defaults_to_openwrt_s() {
        assert_eq!(config(&["sh"]).socket, PathBuf::from(SOCKET));
    }

    #[test]
    fn socket_flag_sets_the_socket() {
        assert_eq!(
            config(&["--socket", "/tmp/u.sock", "sh"]).socket,
            PathBuf::from("/tmp/u.sock")
        );
    }

    #[test]
    fn common_flags_come_before_the_command() {
        assert_eq!(parse_str(&["-h", "sh"]).unwrap(), Request::Help);
        assert_eq!(config(&["--syslog", "sh", "-v"]).command, ["sh", "-v"]);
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
