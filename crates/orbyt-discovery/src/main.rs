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

use std::{
    io::{self, Write as _},
    pin::pin,
    process::ExitCode,
};

use compio::runtime::Runtime;
use futures_channel::oneshot;
use futures_util::{FutureExt as _, future, select_biased};
use orbyt_daemon::EXIT_USAGE;

use crate::{
    args::{HiArgs, Request},
    host::Host,
    net::Interface,
};

/// The daemon's name in its records.
const IDENT: &str = "orbyt-discovery";

/// Why the daemon failed.
#[derive(Debug, thiserror::Error)]
enum Failure {
    #[error("cannot start the logger")]
    Logger(#[from] orbyt_daemon::InstallError),
    #[error("cannot start the runtime")]
    Runtime(#[source] io::Error),
    #[error("no interface {name}")]
    Interface {
        name: String,
        #[source]
        source: io::Error,
    },
    #[error("cannot wait for signals")]
    Signal(#[source] io::Error),
    #[error("WS-Discovery failed")]
    Wsd(#[source] io::Error),
    #[error("mDNS failed")]
    Mdns(#[source] io::Error),
    #[error("cannot write to standard output")]
    Stdout(#[source] io::Error),
}

fn main() -> ExitCode {
    let request = match args::parse(std::env::args_os().skip(1)) {
        Ok(request) => request,
        Err(error) => {
            eprintln!("{IDENT}: {error}\nTry '{IDENT} --help'.");
            return ExitCode::from(EXIT_USAGE);
        }
    };
    match run(request) {
        Ok(()) => ExitCode::SUCCESS,
        Err(failure) => {
            orbyt_daemon::report(&failure);
            ExitCode::FAILURE
        }
    }
}

fn run(request: Request) -> Result<(), Failure> {
    match request {
        Request::Help => print(args::HELP),
        Request::Version => print(&format!("{IDENT} {}\n", env!("CARGO_PKG_VERSION"))),
        Request::Serve(HiArgs { host, sink, level }) => {
            orbyt_daemon::install_logger(IDENT, sink, level)?;
            let runtime = Runtime::new().map_err(Failure::Runtime)?;
            runtime.block_on(serve(&host))
        }
    }
}

/// Runs both responders until a signal asks them to stop or one of them
/// fails; either way, the other says goodbye before the daemon exits.
async fn serve(host: &Host) -> Result<(), Failure> {
    let interface = Interface::find(&host.interface).map_err(|source| Failure::Interface {
        name: host.interface.clone(),
        source,
    })?;
    let (stop_wsd, wsd_stopped) = oneshot::channel();
    let (stop_mdns, mdns_stopped) = oneshot::channel();
    let mut wsd = pin!(wsd::serve(host, &interface, wsd_stopped).fuse());
    let mut mdns = pin!(mdns::serve(host, &interface, mdns_stopped).fuse());
    let mut signalled = pin!(orbyt_daemon::stop_requested().fuse());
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
        signal_outcome.map_err(Failure::Signal),
        wsd_outcome.unwrap_or(Ok(())).map_err(Failure::Wsd),
        mdns_outcome.unwrap_or(Ok(())).map_err(Failure::Mdns),
    ];
    let mut failures = failures.into_iter().filter_map(Result::err);
    let first = failures.next();
    failures.for_each(|failure| orbyt_daemon::report(&failure));
    first.map_or(Ok(()), Err)
}

/// Resolves when `future` does, or never when `enabled` is false: a branch
/// of a `select!` that only some turns of a loop wait on.
pub(crate) async fn when<F: Future>(enabled: bool, future: F) -> F::Output {
    if enabled {
        future.await
    } else {
        future::pending().await
    }
}

fn print(text: &str) -> Result<(), Failure> {
    let mut stdout = io::stdout().lock();
    stdout
        .write_all(text.as_bytes())
        .and_then(|()| stdout.flush())
        .map_err(Failure::Stdout)
}
