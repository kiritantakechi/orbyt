//! orbyt-discovery: announces the router's file share on the LAN, to
//! Windows by WS-Discovery and to Apple devices by mDNS/DNS-SD.
//!
//! Windows lists the router under Network once a WS-Discovery Hello or
//! ProbeMatch names it as a computer and its metadata, served over HTTP on
//! port 5357, gives its name and workgroup. Finder lists it once
//! `_smb._tcp.local` points at `<name>.local`, whose address the same
//! responder answers. One daemon, no privileges, on one interface.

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

/// The daemon, as its records and messages name it.
const DAEMON: Daemon = Daemon::new("orbyt-discovery", env!("CARGO_PKG_VERSION"), args::HELP);

/// How long a protocol whose responder failed waits before it starts again.
const RETRY_PAUSE: Duration = Duration::from_secs(30);

/// Why the daemon stopped serving.
#[derive(Debug, thiserror::Error)]
enum ServeError {
    /// The interface to announce on is not there.
    #[error("no interface {name}")]
    Interface {
        name: String,
        #[source]
        source: io::Error,
    },
    /// The stop signals cannot be caught.
    #[error("cannot catch the stop signals")]
    Signal(#[source] io::Error),
}

/// Why a protocol's responder ended before it was asked to.
#[derive(Debug, thiserror::Error)]
#[error("{protocol} failed; it starts again in {} s", RETRY_PAUSE.as_secs())]
struct ProtocolError {
    protocol: &'static str,
    source: io::Error,
}

fn main() -> ExitCode {
    DAEMON.main(args::parse(env::args_os().skip(1)), async |host| {
        serve(&host).await
    })
}

/// Announces the router by both protocols until a signal asks the daemon to
/// stop, and both have said goodbye.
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
        // The responders wait for it until they get it.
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

/// Runs `protocol`'s responder until `stop`, and starts it again when it
/// fails: neither protocol ends with the other's trouble.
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
