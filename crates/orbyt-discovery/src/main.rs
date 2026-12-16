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

use std::{env, io, pin::pin, process::ExitCode};

use futures_channel::oneshot;
use futures_util::{FutureExt as _, select_biased};
use orbyt_daemon::{Daemon, ErrorExt as _, Stop};

use crate::{host::Host, net::Interface};

/// The daemon, as its records and messages name it.
const DAEMON: Daemon = Daemon::new("orbyt-discovery", env!("CARGO_PKG_VERSION"), args::HELP);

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
    /// WS-Discovery's responder failed.
    #[error("WS-Discovery failed")]
    Wsd(#[source] io::Error),
    /// mDNS's responder failed.
    #[error("mDNS failed")]
    Mdns(#[source] io::Error),
}

fn main() -> ExitCode {
    DAEMON.main(args::parse(env::args_os().skip(1)), async |host| {
        serve(&host).await
    })
}

/// Runs both responders until a signal asks them to stop or one of them
/// fails; either way, the other says goodbye before the daemon exits.
async fn serve(host: &Host) -> Result<(), ServeError> {
    let interface = Interface::find(&host.interface).map_err(|source| ServeError::Interface {
        name: host.interface.clone(),
        source,
    })?;
    let (stop_wsd, wsd_stopped) = oneshot::channel();
    let (stop_mdns, mdns_stopped) = oneshot::channel();
    let mut wsd = pin!(wsd::serve(host, &interface, wsd_stopped).fuse());
    let mut mdns = pin!(mdns::serve(host, &interface, mdns_stopped).fuse());
    let mut signalled = pin!(Stop::requested().fuse());
    let mut stops = Some((stop_wsd, stop_mdns));
    let (mut wsd_outcome, mut mdns_outcome, mut signal_outcome) = (None, None, Ok(()));
    while wsd_outcome.is_none() || mdns_outcome.is_none() {
        select_biased! {
            outcome = signalled => signal_outcome = outcome,
            outcome = wsd => wsd_outcome = Some(outcome),
            outcome = mdns => mdns_outcome = Some(outcome),
        }
        // Whatever woke the loop ends the run: a signal, or a responder
        // that returned, which it does only on a failure.
        if let Some((stop_wsd, stop_mdns)) = stops.take() {
            log::info!("stopping");
            // A responder that already returned has dropped its receiver.
            let _ = (stop_wsd.send(()), stop_mdns.send(()));
        }
    }
    let failures = [
        signal_outcome.map_err(ServeError::Signal),
        wsd_outcome.unwrap_or(Ok(())).map_err(ServeError::Wsd),
        mdns_outcome.unwrap_or(Ok(())).map_err(ServeError::Mdns),
    ];
    let mut failures = failures.into_iter().filter_map(Result::err);
    let first = failures.next();
    failures.for_each(|failure| failure.report());
    first.map_or(Ok(()), Err)
}
