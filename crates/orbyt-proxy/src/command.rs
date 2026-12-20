//! The four commands.

use std::{
    io,
    path::{Path, PathBuf},
    process::{Command as Process, ExitStatus},
    time::SystemTime,
};

use orbyt_daemon::ErrorExt as _;

use crate::{
    args::{Command, Config},
    dns, honk,
    http::{self, Client, Url},
    model::{self, Model, ModelError, Subscription},
    nodes, output,
    subscription::{self, Cache},
};

/// honk's service, which checks a configuration and reloads honk.
const HONK_SERVICE: &str = "/etc/init.d/honk";
/// The User-Agent a subscription is fetched with when the model sets none.
const USER_AGENT: &str = concat!("orbyt-proxy/", env!("CARGO_PKG_VERSION"));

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
    #[error("cannot reload honk")]
    Reload(#[source] io::Error),
}

/// Runs the command `config` names.
///
/// # Errors
///
/// When the model is not one, or any part of the command fails.
pub(crate) fn run(config: &Config) -> Result<(), Failure> {
    let Some(model) = model::load(&config.model)? else {
        if config.command == Command::Check {
            return Err(Failure::NoModel(config.model.clone()));
        }
        log::info!(
            "{} holds no model: the backend's configuration is not the engine's",
            config.model.display()
        );
        return Ok(());
    };
    let cache = Cache::new(&config.cache);
    match config.command {
        Command::Check => {
            let rendering = render(&model, &cache)?;
            log::info!("the model renders: {} bytes for honk", rendering.len());
            Ok(())
        }
        Command::Fetch { all } => fetch(&model, &cache, all),
        Command::Render => write(&model, &cache, &config.output).map(|_| ()),
        Command::Update => {
            let fetched = fetch(&model, &cache, false);
            if write(&model, &cache, &config.output)? {
                reload()?;
            }
            fetched
        }
    }
}

/// honk's configuration of the model, with the cached subscriptions.
fn render(model: &Model, cache: &Cache) -> Result<String, Failure> {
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
    let rendering = honk::render(model, &nodes);
    if !rendering.left_out.is_empty() {
        log::warn!(
            "{} of {} nodes left out, as honk does not dial their scheme: {}",
            rendering.left_out.len(),
            nodes.len(),
            rendering.left_out.join(", ")
        );
    }
    Ok(rendering.text)
}

/// Writes honk's configuration to `output` if it changed, once honk's own
/// check, as its service would run it, has passed it; says whether it wrote.
/// What the check and the service say goes to standard error, as the
/// engine's own messages do.
fn write(model: &Model, cache: &Cache, output: &Path) -> Result<bool, Failure> {
    let text = render(model, cache)?;
    let written = output::write_checked(output, text.as_bytes(), |new| {
        if !Path::new(HONK_SERVICE).exists() {
            log::debug!("no {HONK_SERVICE}: honk's check is left out");
            return Ok(());
        }
        let status = Process::new(HONK_SERVICE)
            .arg("check")
            .arg(new)
            .stdout(io::stderr())
            .status()?;
        succeeded(status).map_err(|()| io::Error::other("honk does not accept the configuration"))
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

/// Has honk reread its configuration; its service does nothing while honk
/// is stopped.
fn reload() -> Result<(), Failure> {
    let status = Process::new(HONK_SERVICE)
        .arg("reload")
        .stdout(io::stderr())
        .status()
        .map_err(Failure::Reload)?;
    succeeded(status)
        .map_err(|()| Failure::Reload(io::Error::other(format!("{HONK_SERVICE} reload: {status}"))))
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
