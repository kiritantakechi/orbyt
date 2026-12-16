//! What a daemon's loop waits on only some of the time.

use std::future;

mod sealed {
    /// Seals [`super::OptionFutureExt`]: an optional future has it, and
    /// nothing else.
    pub trait Sealed {}

    impl<F: Future> Sealed for Option<F> {}
}

/// An optional future as a branch of a `select!`: a loop waits on it in the
/// turns that have one. Sealed: `Option<F>` is its only implementor.
pub trait OptionFutureExt: sealed::Sealed {
    /// What the future resolves to.
    type Output;

    /// Resolves when the future does, or never when there is none.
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
    fn some_future_resolves_as_it_does() {
        assert_eq!(
            poll_once(Some(future::ready(7)).or_pending()),
            Poll::Ready(7)
        );
    }

    #[test]
    fn no_future_never_resolves() {
        assert_eq!(
            poll_once(None::<future::Ready<u8>>.or_pending()),
            Poll::Pending
        );
    }
}
