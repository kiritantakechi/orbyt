//! The command line: the directories, then the command.

use std::{ffi::OsString, path::PathBuf};

use lexopt::{Arg, Parser};
use orbyt_daemon::{Flags, Request};

/// The model's directory on the router.
const MODEL: &str = "/etc/orbyt-proxy";
/// The subscriptions' cache on the router.
const CACHE: &str = "/etc/orbyt-proxy-cache";
/// honk's configuration, as its service reads it.
const HONK: &str = "/etc/honk/config.dae";

/// What `--help` prints.
pub(crate) const HELP: &str = "\
orbyt-proxy: the proxy's model and subscriptions, and the backend's
configuration rendered from them.

Usage: orbyt-proxy [OPTIONS] COMMAND

Commands:
  check   check the model and render it with the cached subscriptions,
          writing nothing
  fetch   fetch the subscriptions that are due into the cache
  render  write the backend's configuration from the model and the cache
  update  fetch what is due, render, and reload the backend if it runs and
          its configuration changed (cron runs it every hour)

Without a *.toml in the model's directory, fetch, render and update do
nothing: the backend's configuration is not the model's then.

Options:
      --model DIR    the model's directory [default: /etc/orbyt-proxy]
      --cache DIR    the subscriptions' cache [default: /etc/orbyt-proxy-cache]
      --output FILE  honk's configuration, which render and update write
                     [default: /etc/honk/config.dae]
      --all          fetch every subscription, due or not
      --syslog       log to the system log, not to standard error
  -v, --verbose      log debug records too
  -h, --help         print this help
  -V, --version      print the version

Exit status: 0 when the command did all it was asked, 1 when any of it
failed, 2 on a usage error.
";

/// What the command line asks for.
#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Config {
    /// The model's directory.
    pub(crate) model: PathBuf,
    /// The subscriptions' cache.
    pub(crate) cache: PathBuf,
    /// honk's configuration.
    pub(crate) output: PathBuf,
    /// The command.
    pub(crate) command: Command,
}

/// A command. Closed: the four the help names.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Command {
    /// Check the model, writing nothing.
    Check,
    /// Fetch the subscriptions that are due, or all of them.
    Fetch {
        /// Every subscription, due or not.
        all: bool,
    },
    /// Write the backend's configuration.
    Render,
    /// Fetch, render and reload.
    Update,
}

/// The command line as parsed: one field per flag, beside the flags every
/// daemon takes.
#[derive(Debug, Default)]
struct LowArgs {
    flags: Flags,
    model: Option<PathBuf>,
    cache: Option<PathBuf>,
    output: Option<PathBuf>,
    all: bool,
    command: Option<OsString>,
}

/// Why the command line is wrong.
#[derive(Debug, thiserror::Error)]
pub(crate) enum UsageError {
    /// A flag is unknown or lacks its value.
    #[error(transparent)]
    Flag(#[from] lexopt::Error),
    /// No command follows the flags.
    #[error("no command: check, fetch, render or update")]
    NoCommand,
    /// The command is none of the four.
    #[error("unknown command {0:?}")]
    UnknownCommand(OsString),
    /// `--all` goes with fetch alone.
    #[error("--all goes with fetch")]
    AllWithoutFetch,
}

/// Reads `args`, which follow the program's name.
///
/// # Errors
///
/// When a flag is unknown or lacks its value, or the command is missing or
/// unknown.
pub(crate) fn parse(
    args: impl IntoIterator<Item = OsString>,
) -> Result<Request<Config>, UsageError> {
    let low = LowArgs::parse(Parser::from_args(args))?;
    low.flags.request(|| {
        let name = low.command.ok_or(UsageError::NoCommand)?;
        let command = match name.to_str() {
            Some("check") => Command::Check,
            Some("fetch") => Command::Fetch { all: low.all },
            Some("render") => Command::Render,
            Some("update") => Command::Update,
            Some(_) | None => return Err(UsageError::UnknownCommand(name)),
        };
        if low.all && !matches!(command, Command::Fetch { .. }) {
            return Err(UsageError::AllWithoutFetch);
        }
        Ok(Config {
            model: low.model.unwrap_or_else(|| PathBuf::from(MODEL)),
            cache: low.cache.unwrap_or_else(|| PathBuf::from(CACHE)),
            output: low.output.unwrap_or_else(|| PathBuf::from(HONK)),
            command,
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
                Arg::Long("model") => low.model = Some(parser.value()?.into()),
                Arg::Long("cache") => low.cache = Some(parser.value()?.into()),
                Arg::Long("output") => low.output = Some(parser.value()?.into()),
                Arg::Long("all") => low.all = true,
                Arg::Value(command) if low.command.is_none() => low.command = Some(command),
                Arg::Value(_) | Arg::Short(_) | Arg::Long(_) => return Err(arg.unexpected()),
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
            panic!("{args:?} asks for no command");
        };
        settings
    }

    #[test]
    fn defaults_are_the_router_s_paths() {
        let config = config(&["render"]);
        assert_eq!(config.model, PathBuf::from(MODEL));
        assert_eq!(config.cache, PathBuf::from(CACHE));
        assert_eq!(config.output, PathBuf::from(HONK));
        assert_eq!(config.command, Command::Render);
    }

    #[test]
    fn flags_set_the_paths() {
        let config = config(&[
            "--model", "/tmp/m", "--cache", "/tmp/c", "--output", "/tmp/o", "check",
        ]);
        assert_eq!(config.model, PathBuf::from("/tmp/m"));
        assert_eq!(config.cache, PathBuf::from("/tmp/c"));
        assert_eq!(config.output, PathBuf::from("/tmp/o"));
        assert_eq!(config.command, Command::Check);
    }

    #[test]
    fn all_goes_with_fetch_alone() {
        assert_eq!(
            config(&["fetch", "--all"]).command,
            Command::Fetch { all: true }
        );
        assert_eq!(config(&["fetch"]).command, Command::Fetch { all: false });
        assert!(matches!(
            parse_str(&["--all", "update"]),
            Err(UsageError::AllWithoutFetch)
        ));
    }

    #[test]
    fn command_is_needed_and_known() {
        assert!(matches!(parse_str(&[]), Err(UsageError::NoCommand)));
        assert!(matches!(
            parse_str(&["apply"]),
            Err(UsageError::UnknownCommand(_))
        ));
        assert!(matches!(
            parse_str(&["check", "render"]),
            Err(UsageError::Flag(_))
        ));
    }

    #[test]
    fn help_needs_no_command() {
        assert_eq!(parse_str(&["-h"]).unwrap(), Request::Help);
    }
}
