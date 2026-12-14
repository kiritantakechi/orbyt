//! The signals that stop a daemon.

use std::{io, pin::pin};

use compio::signal::unix::signal;
use futures_util::future::{self, Either};
use rustix::process::Signal;

/// Waits until the daemon is asked to stop: SIGTERM, as procd sends it, or
/// SIGINT, from a terminal.
///
/// The handlers are in place from the first poll until the future is
/// dropped, so poll it for as long as the daemon runs.
///
/// # Errors
///
/// When a handler cannot be installed.
pub async fn stop_requested() -> io::Result<()> {
    let terminate = pin!(signal(Signal::TERM.as_raw()));
    let interrupt = pin!(signal(Signal::INT.as_raw()));
    match future::select(terminate, interrupt).await {
        Either::Left((result, _)) | Either::Right((result, _)) => result,
    }
}
