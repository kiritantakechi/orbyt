//! How a daemon logs a failure.

use std::{error::Error, iter};

mod sealed {
    /// Seals [`super::ErrorExt`]: every error has it, and nothing else.
    pub trait Sealed {}

    impl<T: std::error::Error + ?Sized> Sealed for T {}
}

/// What a daemon does with an error that stopped it, or that it goes on
/// without. Sealed: every error has it, through a blanket impl.
pub trait ErrorExt: sealed::Sealed {
    /// Logs the error and then each of its causes, one record each, so the
    /// log says what failed and why in prose.
    fn report(&self);
}

impl<T: Error + ?Sized> ErrorExt for T {
    fn report(&self) {
        log::error!("{self}");
        iter::successors(self.source(), |&cause| cause.source())
            .for_each(|cause| log::error!("caused by: {cause}"));
    }
}
