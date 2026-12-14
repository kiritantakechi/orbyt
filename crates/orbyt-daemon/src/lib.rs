//! What Orbyt's daemons share: the logger whose records reach logd, the
//! signals that stop a daemon, and how a failure is logged.
//!
//! Every daemon exits 0 when a signal stopped it, 1 when it failed and 2 when
//! its arguments were wrong ([`EXIT_USAGE`]).

mod logger;
mod report;
mod stop;

pub use crate::{
    logger::{InstallError, Sink, install_logger},
    report::report,
    stop::stop_requested,
};

/// The exit status of a run whose arguments were wrong.
pub const EXIT_USAGE: u8 = 2;
