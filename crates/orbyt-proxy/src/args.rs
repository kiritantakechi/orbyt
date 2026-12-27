//! The command line: the directories, then the command.

use std::{ffi::OsString, path::PathBuf};

use lexopt::{Arg, Parser};
use orbyt_daemon::{Flags, Request};

use crate::backend::{Backend, UnknownBackend};

/// Candidate model directories searched in order: administrator configuration
/// overrides the firmware's shipped fallback model.
const MODEL: [&str; 2] = ["/etc/orbyt-proxy", "/usr/share/orbyt-proxy"];
/// Default directory storing cached subscription link lists on the router.
const CACHE: &str = "/etc/orbyt-proxy-cache";

/// What `--help` prints.
pub(crate) const HELP: &str = "\
orbyt-proxy: the proxy's model and subscriptions, and the backend's
configuration rendered from them.

Usage: orbyt-proxy [OPTIONS] COMMAND

Commands:
  check         check the model and render it with the cached
                subscriptions, writing nothing
  fetch         fetch the subscriptions that are due into the cache
  render        write the backend's configuration from the model and the
                cache
  update        fetch what is due, render, and have a running backend
                reload what changed (cron runs it every hour)
  status        print what the proxy's page shows, as JSON: the backend,
                the model, its subscriptions as the cache holds them, the
                nodes each backend leaves out, the API; nothing secret
  use BACKEND   make sing-box or honk the proxy's backend: render its
                configuration, stop and disable the other, and enable and
                start it if the proxy is

The backend is the one /etc/config/orbyt-proxy selects unless --backend
names another. fetch, update and use run one at a time: each waits for the
one before.

Options:
      --model DIR        the model's directory [default: /etc/orbyt-proxy,
                         or /usr/share/orbyt-proxy while that has no model]
      --cache DIR        the subscriptions' cache
                         [default: /etc/orbyt-proxy-cache]
      --backend BACKEND  render for sing-box or honk, which check, render
                         and update take
      --output FILE      the configuration render and update write
                         [default: the backend's, /etc/sing-box/config.json
                         or /etc/honk/config.dae]
      --all              fetch every subscription, due or not, which
                         fetch and update take
      --syslog           log to the system log, not to standard error
  -v, --verbose          log debug records too
  -h, --help             print this help
  -V, --version          print the version

Exit status: 0 when the command did all it was asked, 1 when any of it
failed, 2 on a usage error.
";

/// What the command line asks for.
#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Config {
    /// The directories the model may be in: it is in the first that has one.
    pub(crate) model: Vec<PathBuf>,
    /// The subscriptions' cache.
    pub(crate) cache: PathBuf,
    /// The backend to render for, if not the selected one.
    pub(crate) backend: Option<Backend>,
    /// The configuration to write, if not the backend's.
    pub(crate) output: Option<PathBuf>,
    /// The command.
    pub(crate) command: Command,
}

/// A command. Closed: the six the help names.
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
    /// Fetch the subscriptions that are due, or all of them; render and
    /// reload.
    Update {
        /// Every subscription, due or not.
        all: bool,
    },
    /// Print what the proxy's page shows.
    Status,
    /// Make a backend the proxy's.
    Use(Backend),
}

/// The command line as parsed: one field per flag, beside the flags every
/// daemon takes.
#[derive(Debug, Default)]
struct LowArgs {
    flags: Flags,
    model: Option<PathBuf>,
    cache: Option<PathBuf>,
    backend: Option<OsString>,
    output: Option<PathBuf>,
    all: bool,
    command: Option<OsString>,
    argument: Option<OsString>,
}

/// Why the command line is wrong.
#[derive(Debug, thiserror::Error)]
pub(crate) enum UsageError {
    /// A flag is unknown or lacks its value.
    #[error(transparent)]
    Flag(#[from] lexopt::Error),
    /// No command follows the flags.
    #[error("no command: check, fetch, render, update, status or use")]
    NoCommand,
    /// The command is none of the six.
    #[error("unknown command {0:?}")]
    UnknownCommand(OsString),
    /// A backend is no backend.
    #[error(transparent)]
    Backend(#[from] UnknownBackend),
    /// `use` names no backend.
    #[error("use needs a backend: sing-box or honk")]
    NoBackend,
    /// A command that takes no argument has one.
    #[error("{0} takes no argument")]
    Argument(&'static str),
    /// A flag goes with other commands.
    #[error("{flag} goes with {commands}")]
    Misplaced {
        flag: &'static str,
        commands: &'static str,
    },
}

/// Reads `args`, which follow the program's name.
///
/// # Errors
///
/// When a flag is unknown, lacks its value or goes with another command, or
/// the command is missing or unknown.
pub(crate) fn parse(
    args: impl IntoIterator<Item = OsString>,
) -> Result<Request<Config>, UsageError> {
    let low = LowArgs::parse(Parser::from_args(args))?;
    low.flags.request(|| {
        let name = low.command.ok_or(UsageError::NoCommand)?;
        let backend = |text: OsString| -> Result<Backend, UsageError> {
            Ok(text.to_string_lossy().parse::<Backend>()?)
        };
        let mut argument = low.argument;
        let (command, name) = match name.to_str() {
            Some("check") => (Command::Check, "check"),
            Some("fetch") => (Command::Fetch { all: low.all }, "fetch"),
            Some("render") => (Command::Render, "render"),
            Some("update") => (Command::Update { all: low.all }, "update"),
            Some("status") => (Command::Status, "status"),
            Some("use") => {
                let argument = argument.take().ok_or(UsageError::NoBackend)?;
                (Command::Use(backend(argument)?), "use")
            }
            Some(_) | None => return Err(UsageError::UnknownCommand(name)),
        };
        let misplaced = |flag, commands| UsageError::Misplaced { flag, commands };
        if argument.is_some() {
            return Err(UsageError::Argument(name));
        }
        if low.all && !matches!(command, Command::Fetch { .. } | Command::Update { .. }) {
            return Err(misplaced("--all", "fetch and update"));
        }
        if low.backend.is_some()
            && matches!(
                command,
                Command::Fetch { .. } | Command::Status | Command::Use(_)
            )
        {
            return Err(misplaced("--backend", "check, render and update"));
        }
        if low.output.is_some() && !matches!(command, Command::Render | Command::Update { .. }) {
            return Err(misplaced("--output", "render and update"));
        }
        Ok(Config {
            model: low
                .model
                .map_or_else(|| MODEL.map(PathBuf::from).to_vec(), |model| vec![model]),
            cache: low.cache.unwrap_or_else(|| PathBuf::from(CACHE)),
            backend: low.backend.map(backend).transpose()?,
            output: low.output,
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
                Arg::Long("backend") => low.backend = Some(parser.value()?),
                Arg::Long("output") => low.output = Some(parser.value()?.into()),
                Arg::Long("all") => low.all = true,
                Arg::Value(command) if low.command.is_none() => low.command = Some(command),
                Arg::Value(argument) if low.argument.is_none() => low.argument = Some(argument),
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
        assert_eq!(config.model, MODEL.map(PathBuf::from));
        assert_eq!(config.cache, PathBuf::from(CACHE));
        assert_eq!(config.backend, None);
        assert_eq!(config.output, None);
        assert_eq!(config.command, Command::Render);
    }

    #[test]
    fn flags_set_the_paths_and_the_backend() {
        let config = config(&[
            "--model",
            "/tmp/m",
            "--cache",
            "/tmp/c",
            "--backend",
            "sing-box",
            "--output",
            "/tmp/o",
            "update",
        ]);
        assert_eq!(config.model, [PathBuf::from("/tmp/m")]);
        assert_eq!(config.cache, PathBuf::from("/tmp/c"));
        assert_eq!(config.backend, Some(Backend::SingBox));
        assert_eq!(config.output, Some(PathBuf::from("/tmp/o")));
        assert_eq!(config.command, Command::Update { all: false });
    }

    #[test]
    fn use_names_a_backend() {
        assert_eq!(
            config(&["use", "sing-box"]).command,
            Command::Use(Backend::SingBox)
        );
        assert_eq!(
            config(&["use", "honk"]).command,
            Command::Use(Backend::Honk)
        );
        assert!(matches!(parse_str(&["use"]), Err(UsageError::NoBackend)));
        assert!(matches!(
            parse_str(&["use", "dae"]),
            Err(UsageError::Backend(_))
        ));
    }

    #[test]
    fn flags_go_with_their_commands() {
        assert_eq!(
            config(&["fetch", "--all"]).command,
            Command::Fetch { all: true }
        );
        assert_eq!(config(&["fetch"]).command, Command::Fetch { all: false });
        assert_eq!(
            config(&["--all", "update"]).command,
            Command::Update { all: true }
        );
        assert_eq!(config(&["status"]).command, Command::Status);
        for (args, said) in [
            (&["--all", "render"][..], "--all goes with fetch and update"),
            (
                &["--backend", "honk", "use", "sing-box"][..],
                "--backend goes with check, render and update",
            ),
            (
                &["--backend", "honk", "status"][..],
                "--backend goes with check, render and update",
            ),
            (
                &["--output", "/tmp/o", "check"][..],
                "--output goes with render and update",
            ),
            (&["render", "honk"][..], "render takes no argument"),
        ] {
            assert_eq!(parse_str(args).unwrap_err().to_string(), said, "{args:?}");
        }
    }

    #[test]
    fn command_is_needed_and_known() {
        assert!(matches!(parse_str(&[]), Err(UsageError::NoCommand)));
        assert!(matches!(
            parse_str(&["apply"]),
            Err(UsageError::UnknownCommand(_))
        ));
        assert!(matches!(
            parse_str(&["use", "honk", "now"]),
            Err(UsageError::Flag(_))
        ));
    }

    #[test]
    fn help_needs_no_command() {
        assert_eq!(parse_str(&["-h"]).unwrap(), Request::Help);
    }
}
