//! Graceful shutdown signal listener for `SIGTERM` and `SIGINT`.

use std::{io, pin::pin};

use compio::signal::unix::signal;
use futures_util::future::{self, Either};
use rustix::process::Signal;

/// Namespace for waiting on daemon termination signals (`SIGTERM` from `procd`
/// and `SIGINT` from an interactive terminal).
#[derive(Debug)]
pub enum Stop {}

impl Stop {
    /// Resolves when the process receives `SIGTERM` or `SIGINT`.
    ///
    /// Signal handlers are installed on first poll and unregistered when the
    /// returned future is dropped, so callers should keep polling the future
    /// for the duration of the server loop.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if either signal handler cannot be registered.
    pub async fn requested() -> io::Result<()> {
        let terminate = pin!(signal(Signal::TERM.as_raw()));
        let interrupt = pin!(signal(Signal::INT.as_raw()));
        match future::select(terminate, interrupt).await {
            Either::Left((result, _)) | Either::Right((result, _)) => result,
        }
    }
}
