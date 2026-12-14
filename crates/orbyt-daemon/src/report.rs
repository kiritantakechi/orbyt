//! How a daemon logs the failure that stopped it.

use std::{error::Error, iter};

/// Logs `error` and then each of its causes, one record each, so the log
/// says what failed and why in prose.
pub fn report(error: &dyn Error) {
    log::error!("{error}");
    iter::successors(error.source(), |&cause| cause.source())
        .for_each(|cause| log::error!("caused by: {cause}"));
}
