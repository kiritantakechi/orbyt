//! orbyt-terminal: shells on pseudo-terminals, served over ubus for LuCI's
//! terminal page.
//!
//! The page calls `orbyt.terminal open` through uhttpd, which checks the
//! caller's LuCI session against its ACL. Each terminal then gets an object
//! of its own, `orbyt.terminal.<id>`, whose subscribers uhttpd streams its
//! output to as server-sent events; input, size and acknowledgements come
//! back as calls. No port of its own, no login of its own: LuCI's HTTPS and
//! LuCI's session are the terminal's.

mod args;
mod base64;
mod pty;
mod server;
mod session;
mod ubus;

use std::{env, process::ExitCode};

use orbyt_daemon::Daemon;

/// The daemon, as its records and messages name it.
const DAEMON: Daemon = Daemon::new("orbyt-terminal", env!("CARGO_PKG_VERSION"), args::HELP);

fn main() -> ExitCode {
    DAEMON.main(args::parse(env::args_os().skip(1)), async |config| {
        server::serve(&config).await
    })
}
