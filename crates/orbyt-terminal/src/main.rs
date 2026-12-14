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

use std::{
    io::{self, Write as _},
    process::ExitCode,
};

use compio::runtime::Runtime;
use orbyt_daemon::EXIT_USAGE;

use crate::args::{HiArgs, Request};

/// The daemon's name in its records.
const IDENT: &str = "orbyt-terminal";

/// Why the daemon failed.
#[derive(Debug, thiserror::Error)]
enum Failure {
    #[error("cannot start the logger")]
    Logger(#[from] orbyt_daemon::InstallError),
    #[error("cannot start the runtime")]
    Runtime(#[source] io::Error),
    #[error(transparent)]
    Serve(#[from] server::ServeError),
    #[error("cannot write to standard output")]
    Stdout(#[source] io::Error),
}

fn main() -> ExitCode {
    let request = match args::parse(std::env::args_os().skip(1)) {
        Ok(request) => request,
        Err(error) => {
            eprintln!("{IDENT}: {error}\nTry '{IDENT} --help'.");
            return ExitCode::from(EXIT_USAGE);
        }
    };
    match run(request) {
        Ok(()) => ExitCode::SUCCESS,
        Err(failure) => {
            orbyt_daemon::report(&failure);
            ExitCode::FAILURE
        }
    }
}

fn run(request: Request) -> Result<(), Failure> {
    match request {
        Request::Help => print(args::HELP),
        Request::Version => print(&format!("{IDENT} {}\n", env!("CARGO_PKG_VERSION"))),
        Request::Serve(HiArgs {
            config,
            sink,
            level,
        }) => {
            orbyt_daemon::install_logger(IDENT, sink, level)?;
            let runtime = Runtime::new().map_err(Failure::Runtime)?;
            Ok(runtime.block_on(server::serve(&config))?)
        }
    }
}

fn print(text: &str) -> Result<(), Failure> {
    let mut stdout = io::stdout().lock();
    stdout
        .write_all(text.as_bytes())
        .and_then(|()| stdout.flush())
        .map_err(Failure::Stdout)
}
