//! The six commands.

mod switch;

use std::{
    ffi::OsStr,
    fs::File,
    io::{self, Write as _},
    os::unix::fs::OpenOptionsExt as _,
    path::{Path, PathBuf},
    process::Command as Process,
    time::SystemTime,
};

use orbyt_daemon::ErrorExt as _;

use crate::{
    args::{Command, Config},
    backend::{Backend, UnknownBackend},
    dns,
    http::{self, Client},
    model::{self, Model, ModelError, Subscription},
    nodes, output,
    status::Status,
    subscription::{self, Cache, CacheError},
};

/// The User-Agent a subscription is fetched with when the model sets none.
const USER_AGENT: &str = concat!("orbyt-proxy/", env!("CARGO_PKG_VERSION"));
/// The option that names the proxy's backend.
const SELECTION: &str = "orbyt-proxy.proxy.backend";
/// Exclusive lock serializing `fetch`, `update`, and `use` runs across LuCI,
/// `cron`, and CLI invocations. Backend init scripts run `render` without this
/// lock so service reloads can proceed concurrently via [`output::write_checked`].
const LOCK: &str = "/var/run/orbyt-proxy.lock";

/// Why a command failed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum Failure {
    #[error(transparent)]
    Model(#[from] ModelError),
    #[error(transparent)]
    Trust(#[from] http::TrustError),
    #[error(transparent)]
    Cache(#[from] CacheError),
    #[error("cannot write {}", .0.display())]
    Write(PathBuf, #[source] io::Error),
    #[error("{0} of the subscriptions due could not be fetched; their last good copies stay")]
    Fetches(usize),
    #[error("/etc/config/orbyt-proxy selects no backend of the firmware's")]
    Selected(#[from] UnknownBackend),
    #[error("cannot {action} {service}")]
    Service {
        service: &'static str,
        action: &'static str,
        #[source]
        source: io::Error,
    },
    #[error("{0} is not installed: {path}", path = .0.service())]
    NotInstalled(Backend),
    #[error("cannot select {0}")]
    Switch(Backend, #[source] io::Error),
    #[error("cannot take orbyt-proxy's lock")]
    Lock(#[source] io::Error),
    #[error("cannot print the status")]
    Print(#[source] io::Error),
}

/// Runs the command `config` names.
///
/// # Errors
///
/// When the model is not one, or any part of the command fails.
pub(crate) fn run(config: &Config) -> Result<(), Failure> {
    let cache = Cache::new(&config.cache);
    let _lock = match config.command {
        Command::Fetch { .. } | Command::Update { .. } | Command::Use(_) => {
            Some(lock(Path::new(LOCK))?)
        }
        Command::Check | Command::Render | Command::Status => None,
    };
    let backend = || config.backend.map_or_else(selected, Ok);
    let output = |backend: Backend| {
        config
            .output
            .clone()
            .unwrap_or_else(|| PathBuf::from(backend.configuration()))
    };
    match (config.command, model::load(&config.model)) {
        (Command::Status, model) => {
            print(&Status::of(model, &cache, selected()?, SystemTime::now()))
        }
        (_, Err(error)) => Err(error.into()),
        (Command::Check, Ok(model)) => {
            let backend = backend()?;
            let text = render(&model, &cache, backend)?;
            log::info!("the model renders: {} bytes for {backend}", text.len());
            Ok(())
        }
        (Command::Fetch { all }, Ok(model)) => fetch(&model, &cache, all),
        (Command::Render, Ok(model)) => {
            let backend = backend()?;
            write(&model, &cache, backend, &output(backend))
        }
        (Command::Update { all }, Ok(model)) => {
            let backend = backend()?;
            let fetched = fetch(&model, &cache, all);
            write(&model, &cache, backend, &output(backend))?;
            service(backend, "reload")?;
            fetched
        }
        (Command::Use(to), Ok(model)) => switch::run(&model, &cache, to),
    }
}

/// The lock at `path`, once the run before has let it go: it goes with the
/// file when the run ends, however it ends.
fn lock(path: &Path) -> Result<File, Failure> {
    let file = File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .mode(0o600)
        .custom_flags(orbyt_daemon::O_NOFOLLOW)
        .open(path)
        .map_err(Failure::Lock)?;
    if file.try_lock().is_err() {
        log::info!("another run of orbyt-proxy goes on: waiting for it");
        file.lock().map_err(Failure::Lock)?;
    }
    Ok(file)
}

/// Prints `status` as one line of JSON.
fn print(status: &Status) -> Result<(), Failure> {
    let mut stdout = io::stdout().lock();
    serde_json::to_writer(&mut stdout, status)
        .map_err(io::Error::from)
        .and_then(|()| writeln!(stdout))
        .map_err(Failure::Print)
}

/// The backend /etc/config/orbyt-proxy selects: the default where it
/// selects none, or there is no uci, off the router.
fn selected() -> Result<Backend, Failure> {
    let answer = match Process::new("uci").args(["-q", "get", SELECTION]).output() {
        Ok(answer) if answer.status.success() => answer,
        Ok(_) => return Ok(Backend::DEFAULT),
        Err(error) => {
            let default = Backend::DEFAULT;
            log::debug!("cannot ask uci which backend is selected ({error}): {default}");
            return Ok(default);
        }
    };
    Ok(String::from_utf8_lossy(&answer.stdout)
        .trim()
        .parse::<Backend>()?)
}

/// The backend's configuration of the model, with the cached subscriptions.
fn render(model: &Model, cache: &Cache, backend: Backend) -> Result<String, Failure> {
    let nodes = nodes::assemble(model, &cache.read_all(&model.subscriptions)?);
    let rendering = backend.render(model, &nodes);
    if !rendering.left_out.is_empty() {
        log::warn!(
            "{} left out, as {backend} cannot dial them: {}",
            rendering.left_out.len(),
            rendering
                .left_out
                .iter()
                .map(ToString::to_string)
                .collect::<Vec<_>>()
                .join(", ")
        );
    }
    Ok(rendering.text)
}

/// Writes the backend's configuration to `output` if it changed, once the
/// backend's own check, as its service would run it, has passed it. What the
/// check and the service say goes to standard error, as the engine's own
/// messages do.
fn write(model: &Model, cache: &Cache, backend: Backend, output: &Path) -> Result<(), Failure> {
    let text = render(model, cache, backend)?;
    let written = output::write_checked(output, text.as_bytes(), |new| {
        if !is_installed(backend) {
            log::debug!("{backend} is not installed: its check is left out");
            return Ok(());
        }
        execute(backend.service(), [OsStr::new("check"), new.as_os_str()]).map_err(|error| {
            io::Error::other(format!(
                "{backend} does not accept the configuration: {error}"
            ))
        })
    })
    .map_err(|error| Failure::Write(output.to_owned(), error))?;
    if written {
        log::info!("wrote {}", output.display());
    }
    Ok(())
}

/// Runs `program` with `args`; what it prints goes to standard error, as the
/// engine's own messages do.
///
/// # Errors
///
/// When it cannot run, or fails.
fn execute(program: &str, args: impl IntoIterator<Item: AsRef<OsStr>>) -> io::Result<()> {
    let status = Process::new(program)
        .args(args)
        .stdout(io::stderr())
        .status()?;
    if status.success() {
        Ok(())
    } else {
        Err(io::Error::other(format!("{program}: {status}")))
    }
}

/// Runs the backend's service with `action`: `reload` does nothing while the
/// backend is stopped, or has what it runs with already.
fn service(backend: Backend, action: &'static str) -> Result<(), Failure> {
    let service = backend.service();
    execute(service, [action]).map_err(|source| Failure::Service {
        service,
        action,
        source,
    })
}

/// Whether the firmware has `backend`.
fn is_installed(backend: Backend) -> bool {
    Path::new(backend.service()).exists()
}

/// Fetches the subscriptions due, or all of them, into the cache, each from
/// the next when one fails: a failed one keeps its last good copy.
fn fetch(model: &Model, cache: &Cache, all: bool) -> Result<(), Failure> {
    let names: Vec<&str> = model
        .subscriptions
        .iter()
        .map(|subscription| subscription.name.as_str())
        .collect();
    match cache.prune(&names) {
        Ok(0) => {}
        Ok(removed) => {
            log::info!("removed {removed} copies of subscriptions the model no longer names");
        }
        Err(error) => {
            log::warn!("cannot remove the copies of subscriptions the model no longer names");
            error.report();
        }
    }
    let now = SystemTime::now();
    let due: Vec<&Subscription> = model
        .subscriptions
        .iter()
        .filter(|subscription| all || cache.is_due(subscription, now))
        .collect();
    if due.is_empty() {
        log::debug!("no subscription is due");
        return Ok(());
    }
    let resolvers = model
        .general
        .bootstrap_resolver
        .map_or_else(dns::wan_resolvers, |resolver| vec![resolver]);
    let client = Client::new(Path::new(http::CA_BUNDLE), resolvers)?;
    let failed = due
        .into_iter()
        .filter(|subscription| !fetch_one(&client, cache, subscription))
        .count();
    if failed == 0 {
        Ok(())
    } else {
        Err(Failure::Fetches(failed))
    }
}

/// Fetches one subscription into the cache; says whether it did.
fn fetch_one(client: &Client, cache: &Cache, subscription: &Subscription) -> bool {
    let name = &subscription.name;
    let agent = subscription.user_agent.as_deref().unwrap_or(USER_AGENT);
    let body = match client.get(&subscription.url, agent) {
        Ok(body) => body,
        Err(error) => {
            log::error!("subscription {name:?}: cannot fetch it; its last good copy stays");
            error.report();
            return false;
        }
    };
    let Some(links) = subscription::links(&body) else {
        log::error!(
            "subscription {name:?}: the answer lists no share link (another client's format?); its \
             last good copy stays. A user_agent the provider answers with links may help."
        );
        return false;
    };
    match cache.store(name, &links, SystemTime::now()) {
        Ok(changed) => {
            let change = if changed { "changed" } else { "unchanged" };
            log::info!("subscription {name:?}: {} links, {change}", links.len());
            true
        }
        Err(error) => {
            log::error!("subscription {name:?}: cannot keep its copy");
            error.report();
            false
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{
        fs,
        os::unix::fs::{PermissionsExt as _, symlink},
        sync::mpsc::{self, RecvTimeoutError},
        thread,
        time::Duration,
    };

    use super::*;
    use crate::testing::Scratch;

    #[test]
    fn a_run_waits_for_the_one_before() {
        let directory = Scratch::new("lock");
        fs::create_dir_all(&*directory).unwrap();
        let path = directory.join("lock");
        let held = lock(&path).unwrap();
        let (taken, took) = mpsc::channel();
        thread::scope(|scope| {
            scope.spawn(|| {
                let _next = lock(&path).unwrap();
                taken.send(()).unwrap();
            });
            let early = took.recv_timeout(Duration::from_millis(300));
            assert_eq!(early, Err(RecvTimeoutError::Timeout));
            drop(held);
            took.recv().unwrap();
        });
    }

    #[test]
    fn lock_is_root_only_and_refuses_symlinks() {
        assert_eq!(LOCK, "/var/run/orbyt-proxy.lock");
        let directory = Scratch::new("lock-mode");
        fs::create_dir_all(&*directory).unwrap();
        let path = directory.join("orbyt-proxy.lock");
        let held = lock(&path).unwrap();
        let mode = held.metadata().unwrap().permissions().mode() & 0o777;
        assert_eq!(mode, 0o600);
        drop(held);

        let target = directory.join("target");
        let linked = directory.join("linked.lock");
        symlink(&target, &linked).unwrap();
        assert!(matches!(lock(&linked), Err(Failure::Lock(_))));
        assert!(!target.exists());
    }
}
