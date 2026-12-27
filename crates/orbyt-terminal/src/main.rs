//! `orbyt-terminal`: pseudo-terminal shell sessions served over `ubus` for
//! LuCI's web terminal page.
//!
//! LuCI invokes `orbyt.terminal` `open` via `uhttpd-mod-ubus`, which enforces
//! session ACL checks and injects `ubus_rpc_session`. Each opened session
//! registers a dedicated `orbyt.terminal.<id>` object whose output is streamed
//! to subscribers as server-sent events while input, window resizes, and flow-
//! control acknowledgements arrive as RPC calls bound to the owning session.

mod args;
mod pty;
mod server;
mod session;
mod ubus;

use std::{env, process::ExitCode};

use orbyt_daemon::Daemon;

/// Binary metadata used for CLI output and log prefixes.
const DAEMON: Daemon = Daemon::new("orbyt-terminal", env!("CARGO_PKG_VERSION"), args::HELP);

fn main() -> ExitCode {
    DAEMON.main(args::parse(env::args_os().skip(1)), async |config| {
        server::serve(&config).await
    })
}
