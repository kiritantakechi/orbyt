//! Combinator turning an `Option<Future>` into a future suitable for `select!`
//! branches.

use std::future;

mod sealed {
    /// Seals [`super::OptionFutureExt`] to `Option<F>` where `F: Future`.
    pub trait Sealed {}

    impl<F: Future> Sealed for Option<F> {}
}

/// Adapts an optional future for conditional `select!` arms: awaits the inner
/// future when `Some`, or stays pending forever when `None`.
///
/// Sealed: implemented exclusively for `Option<F>` where `F: Future`.
pub trait OptionFutureExt: sealed::Sealed {
    /// Output type produced when the inner future resolves.
    type Output;

    /// Returns a future that resolves with the inner future when `Some`, or
    /// remains pending indefinitely when `None`.
    fn or_pending(self) -> impl Future<Output = Self::Output>;
}

impl<F: Future> OptionFutureExt for Option<F> {
    type Output = F::Output;

    async fn or_pending(self) -> F::Output {
        match self {
            Some(future) => future.await,
            None => future::pending().await,
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{
        future,
        pin::pin,
        task::{Context, Poll, Waker},
    };

    use super::*;

    fn poll_once<F: Future>(future: F) -> Poll<F::Output> {
        pin!(future).poll(&mut Context::from_waker(Waker::noop()))
    }

    #[test]
    fn some_future_resolves_with_its_output() {
        assert_eq!(
            poll_once(Some(future::ready(7)).or_pending()),
            Poll::Ready(7)
        );
    }

    #[test]
    fn none_remains_pending() {
        assert_eq!(
            poll_once(None::<future::Ready<u8>>.or_pending()),
            Poll::Pending
        );
    }
}
