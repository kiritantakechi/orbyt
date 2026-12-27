//! Structured logging of error chains across `Error::source`.

use std::{error::Error, iter};

mod sealed {
    /// Seals [`super::ErrorExt`] so only [`std::error::Error`] types implement it.
    pub trait Sealed {}

    impl<T: std::error::Error + ?Sized> Sealed for T {}
}

/// Extension trait for logging an error together with its full [`Error::source`]
/// cause chain.
///
/// Sealed: implemented for every [`std::error::Error`] via a blanket impl.
pub trait ErrorExt: sealed::Sealed {
    /// Logs `self` at `error` level, followed by one `caused by: …` record for
    /// each underlying [`Error::source`].
    fn report(&self);
}

impl<T: Error + ?Sized> ErrorExt for T {
    fn report(&self) {
        log::error!("{self}");
        iter::successors(self.source(), |&cause| cause.source())
            .for_each(|cause| log::error!("caused by: {cause}"));
    }
}
