//! The six commands.

use std::{
    fs::File,
    io::{self, Write as _},
    path::{Path, PathBuf},
    process::{Command as Process, ExitStatus},
    time::SystemTime,
};

use orbyt_daemon::ErrorExt as _;

use crate::{
    args::{Command, Config},
    backend::{Backend, UnknownBackend},
    dns,
    http::{self, Client, Url},
    model::{self, Model, ModelError, Subscription},
    nodes, output,
    status::Status,
    subscription::{self, Cache},
};

/// The User-Agent a subscription is fetched with when the model sets none.
const USER_AGENT: &str = concat!("orbyt-proxy/", env!("CARGO_PKG_VERSION"));
/// The switch's option, which names the backend.
const SWITCH: &str = "orbyt-proxy.proxy.backend";
/// The lock fetch, update and use take, so that one runs at a time
/// (proxy-page D4): the page's, cron's and a push's. A backend's service
/// renders without it, as it does while one of them runs; the rendering's
/// write takes its turn on its directory all the same
/// ([`output::write_checked`]).
const LOCK: &str = "/var/lock/orbyt-proxy";

/// Why a command failed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum Failure {
    #[error(transparent)]
    Model(#[from] ModelError),
    #[error("{} holds no model (*.toml)", .0.display())]
    NoModel(PathBuf),
    #[error(transparent)]
    Trust(#[from] http::TrustError),
    #[error("cannot read the cached copy of subscription {0:?}")]
    Cache(String, #[source] io::Error),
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
    if config.command == Command::Status {
        let status = Status::of(
            model::load(&config.model),
            &cache,
            selected()?,
            SystemTime::now(),
        );
        return print(&status);
    }
    let _lock = match config.command {
        Command::Fetch { .. } | Command::Update { .. } | Command::Use(_) => {
            Some(lock(Path::new(LOCK))?)
        }
        Command::Check | Command::Render | Command::Status => None,
    };
    let model = model::load(&config.model)?;
    let backend = || config.backend.map_or_else(selected, Ok);
    let output = |backend: Backend| {
        config
            .output
            .clone()
            .unwrap_or_else(|| PathBuf::from(backend.configuration()))
    };
    match (config.command, model) {
        (Command::Use(to), model) => switch(model.as_ref(), &cache, to),
        (Command::Check, None) => Err(Failure::NoModel(config.model.clone())),
        (Command::Status, _) => unreachable!("status returned above"),
        (Command::Fetch { .. } | Command::Render | Command::Update { .. }, None) => {
            log::info!(
                "{} holds no model: the backend's configuration is not the engine's",
                config.model.display()
            );
            Ok(())
        }
        (Command::Check, Some(model)) => {
            let backend = backend()?;
            let text = render(&model, &cache, backend)?;
            log::info!("the model renders: {} bytes for {backend}", text.len());
            Ok(())
        }
        (Command::Fetch { all }, Some(model)) => fetch(&model, &cache, all),
        (Command::Render, Some(model)) => {
            let backend = backend()?;
            write(&model, &cache, backend, &output(backend)).map(|_| ())
        }
        (Command::Update { all }, Some(model)) => {
            let backend = backend()?;
            let fetched = fetch(&model, &cache, all);
            if write(&model, &cache, backend, &output(backend))? {
                service(backend, "reload")?;
            }
            fetched
        }
    }
}

/// The lock at `path`, once the run before has let it go: it goes with the
/// file when the run ends, however it ends.
fn lock(path: &Path) -> Result<File, Failure> {
    let file = File::options()
        .create(true)
        .truncate(false)
        .write(true)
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

/// The backend /etc/config/orbyt-proxy selects: honk, the default, where
/// it selects none, or there is no uci, off the router.
fn selected() -> Result<Backend, Failure> {
    let answer = match Process::new("uci").args(["-q", "get", SWITCH]).output() {
        Ok(answer) if answer.status.success() => answer,
        Ok(_) => return Ok(Backend::Honk),
        Err(error) => {
            log::debug!("cannot ask uci which backend is selected ({error}): honk");
            return Ok(Backend::Honk);
        }
    };
    Ok(String::from_utf8_lossy(&answer.stdout)
        .trim()
        .parse::<Backend>()?)
}

/// The backend's configuration of the model, with the cached subscriptions.
fn render(model: &Model, cache: &Cache, backend: Backend) -> Result<String, Failure> {
    let cached = model
        .subscriptions
        .iter()
        .map(|subscription| {
            cache
                .read(&subscription.name)
                .map(|links| (subscription.name.as_str(), links))
                .map_err(|error| Failure::Cache(subscription.name.clone(), error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let nodes = nodes::assemble(model, &cached);
    let rendering = backend.render(model, &nodes);
    if !rendering.left_out.is_empty() {
        log::warn!(
            "{} of {} nodes left out, as {backend} cannot dial them: {}",
            rendering.left_out.len(),
            nodes.len(),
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
/// backend's own check, as its service would run it, has passed it; says
/// whether it wrote. What the check and the service say goes to standard
/// error, as the engine's own messages do.
fn write(model: &Model, cache: &Cache, backend: Backend, output: &Path) -> Result<bool, Failure> {
    let text = render(model, cache, backend)?;
    let service = backend.service();
    let written = output::write_checked(output, text.as_bytes(), |new| {
        if !Path::new(service).exists() {
            log::debug!("no {service}: {backend}'s check is left out");
            return Ok(());
        }
        let status = Process::new(service)
            .arg("check")
            .arg(new)
            .stdout(io::stderr())
            .status()?;
        succeeded(status)
            .map_err(|()| io::Error::other(format!("{backend} does not accept the configuration")))
    })
    .map_err(|error| Failure::Write(output.to_owned(), error))?;
    if written {
        log::info!("wrote {}", output.display());
    }
    Ok(written)
}

/// Whether a command's status says it succeeded.
fn succeeded(status: ExitStatus) -> Result<(), ()> {
    if status.success() { Ok(()) } else { Err(()) }
}

/// Runs the backend's service with `action`: `reload` does nothing while the
/// backend is stopped.
fn service(backend: Backend, action: &'static str) -> Result<(), Failure> {
    let service = backend.service();
    let failure = |source| Failure::Service {
        service,
        action,
        source,
    };
    let status = Process::new(service)
        .arg(action)
        .stdout(io::stderr())
        .status()
        .map_err(failure)?;
    succeeded(status)
        .map_err(|()| failure(io::Error::other(format!("{service} {action}: {status}"))))
}

/// Makes `to` the proxy's backend: renders its configuration from the model,
/// if there is one, which its check must pass; selects it; and if the proxy
/// was on, stops and disables the backend that ran it before it enables and
/// starts `to` (sing-box-backend D2). A backend that is not selected refuses
/// to start, so the selection comes first.
fn switch(model: Option<&Model>, cache: &Cache, to: Backend) -> Result<(), Failure> {
    if !Path::new(to.service()).exists() {
        return Err(Failure::NotInstalled(to));
    }
    let from = selected()?;
    if let Some(model) = model {
        write(model, cache, to, Path::new(to.configuration()))?;
    }
    if from == to {
        log::info!("{to} is the proxy's backend already");
        return Ok(());
    }
    let uci = |args: &[&str]| {
        Process::new("uci")
            .args(args)
            .status()
            .and_then(|status| {
                succeeded(status).map_err(|()| io::Error::other(format!("uci: {status}")))
            })
            .map_err(|error| Failure::Switch(to, error))
    };
    uci(&["set", &format!("{SWITCH}={to}")])?;
    uci(&["commit", "orbyt-proxy"])?;
    let on = Process::new(from.service())
        .arg("enabled")
        .status()
        .is_ok_and(|status| status.success());
    if on {
        for (backend, action) in [
            (from, "stop"),
            (from, "disable"),
            (to, "enable"),
            (to, "start"),
        ] {
            service(backend, action)?;
        }
    }
    let state = if on { "on" } else { "off, as it was" };
    log::info!("{to} is the proxy's backend now; the proxy is {state}");
    Ok(())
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
    let body = match Url::parse(&subscription.url) {
        Ok(url) => client.get(&url, agent),
        Err(error) => {
            log::error!("subscription {name:?}: {error}");
            return false;
        }
    };
    let body = match body {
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
        sync::mpsc::{self, RecvTimeoutError},
        thread,
        time::Duration,
    };

    use super::*;

    #[test]
    fn a_run_waits_for_the_one_before() {
        let path = std::env::temp_dir().join(format!("orbyt-proxy-lock-{}", std::process::id()));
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
        fs::remove_file(path).unwrap();
    }
}
