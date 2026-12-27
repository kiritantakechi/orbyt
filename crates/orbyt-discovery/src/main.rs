//! `orbyt-discovery`: announces the router's SMB file share on the LAN via
//! WS-Discovery (Windows Explorer) and mDNS/DNS-SD (macOS Finder).
//!
//! Windows discovers the router under Network once a WS-Discovery `Hello` or
//! `ProbeMatches` advertises it as a computer and its HTTP metadata exchange
//! on port 5357 reports its hostname and workgroup. Apple devices discover it
//! once `_smb._tcp.local` points at `<name>.local` and the mDNS responder
//! resolves that host's LAN addresses. Both responders run unprivileged inside
//! a single daemon bound to one network interface.

mod args;
mod host;
mod link;
mod mdns;
mod net;
mod random;
mod schedule;
mod wsd;

use std::{env, io, process::ExitCode, time::Duration};

use compio::time::timeout;
use futures_channel::oneshot;
use futures_util::{
    FutureExt as _,
    future::{Shared, join3},
};
use orbyt_daemon::{Daemon, ErrorExt as _, Stop};

use crate::{host::Host, net::Interface};

/// Binary metadata used for CLI output and log prefixes.
const DAEMON: Daemon = Daemon::new("orbyt-discovery", env!("CARGO_PKG_VERSION"), args::HELP);

/// Backoff delay before restarting a protocol responder after a socket error.
const RETRY_PAUSE: Duration = Duration::from_secs(30);

/// Top-level failure terminating the daemon.
#[derive(Debug, thiserror::Error)]
enum ServeError {
    /// Target network interface could not be resolved by name.
    #[error("no interface {name}")]
    Interface {
        name: String,
        #[source]
        source: io::Error,
    },
    /// Termination signal handlers could not be installed.
    #[error("cannot catch the stop signals")]
    Signal(#[source] io::Error),
}

/// Transient responder failure logged before restarting after [`RETRY_PAUSE`].
#[derive(Debug, thiserror::Error)]
#[error("{protocol} failed; restarting in {} s", RETRY_PAUSE.as_secs())]
struct ProtocolError {
    protocol: &'static str,
    #[source]
    source: io::Error,
}

fn main() -> ExitCode {
    DAEMON.main(args::parse(env::args_os().skip(1)), async |host| {
        serve(&host).await
    })
}

/// Runs both WS-Discovery and mDNS responders until `SIGTERM` or `SIGINT`,
/// sending goodbye announcements before exiting.
async fn serve(host: &Host) -> Result<(), ServeError> {
    let interface = Interface::find(&host.interface).map_err(|source| ServeError::Interface {
        name: host.interface.clone(),
        source,
    })?;
    let (sender, stop) = oneshot::channel();
    let stop = stop.shared();
    let signalled = async {
        let signalled = Stop::requested().await;
        log::info!("stopping");
        // Best effort: both responders hold receivers until shutdown completes.
        let _ = sender.send(());
        signalled
    };
    let ((), (), signalled) = join3(
        keep("WS-Discovery", &stop, async |stop| {
            wsd::serve(host, &interface, stop).await
        }),
        keep("mDNS", &stop, async |stop| {
            mdns::serve(host, &interface, stop).await
        }),
        signalled,
    )
    .await;
    signalled.map_err(ServeError::Signal)
}

/// Supervises a single protocol responder until `stop` fires, restarting after
/// [`RETRY_PAUSE`] on failure so one protocol's error never takes down the other.
async fn keep(
    protocol: &'static str,
    stop: &Shared<oneshot::Receiver<()>>,
    serve: impl AsyncFn(Shared<oneshot::Receiver<()>>) -> io::Result<()>,
) {
    while let Err(source) = serve(stop.clone()).await {
        ProtocolError { protocol, source }.report();
        if timeout(RETRY_PAUSE, stop.clone()).await.is_ok() {
            return;
        }
    }
}
