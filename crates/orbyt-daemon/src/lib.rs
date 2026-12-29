//! Shared runtime harness, CLI flag parsing, logging, signal handling,
//! kernel randomness, and Base64 utilities for Orbyt daemons and commands.
//!
//! Every binary parses its common flags through [`Flags`] into a [`Request`],
//! then hands execution to [`Daemon::main`] (for asynchronous daemons running
//! on a single-threaded `compio` runtime) or [`Daemon::command`] (for
//! synchronous CLI commands). Both entry points use the same exit-status
//! contract: `0` on clean completion or signal shutdown, `1` on runtime
//! failure, and `2` on invalid command-line usage.
//!
//! # Examples
//! ```no_run
//! use std::process::ExitCode;
//!
//! use orbyt_daemon::{Daemon, Flags, Stop};
//!
//! const DAEMON: Daemon = Daemon::new("orbyt-example", "0.1.0", "Usage: orbyt-example\n");
//!
//! fn main() -> ExitCode {
//!     let request = Flags::default().request(|| Ok::<(), &'static str>(()));
//!     DAEMON.main(request, async |()| Stop::requested().await)
//! }
//! ```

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

/// `open(2)` flag refusing to follow a symbolic link at the target path (`O_NOFOLLOW`).
pub const O_NOFOLLOW: i32 = rustix::fs::OFlags::NOFOLLOW.bits().cast_signed();
