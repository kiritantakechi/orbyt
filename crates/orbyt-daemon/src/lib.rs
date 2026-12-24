//! What Orbyt's daemons share: the flags every one takes, the run from its
//! command line to its exit status, the logger whose records reach logd, the
//! signals that stop it, how a failure is logged, the waits and the randomness
//! of its loops, and base64.
//!
//! Every daemon exits 0 when a signal stopped it, 1 when it failed and 2 when
//! its arguments were wrong ([`Daemon::main`]). A command does as a daemon
//! does, without the runtime a daemon serves on ([`Daemon::command`]).

mod base64;
mod daemon;
mod flags;
mod logger;
mod random;
mod report;
mod stop;
mod wait;

pub use crate::{
    base64::Base64,
    daemon::Daemon,
    flags::{Flags, Logging, Request},
    random::Random,
    report::ErrorExt,
    stop::Stop,
    wait::OptionFutureExt,
};
