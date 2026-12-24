//! orbyt-proxy: the proxy's model, its subscriptions, and the backend's
//! configuration rendered from the two (proxy-engine D1).
//!
//! The model is every `*.toml` of one directory, merged in name order: the
//! subscriptions, the router's own nodes, the groups that choose among them,
//! the rules that route by them, DNS and the backend's API. `fetch` keeps the
//! last good copy of each subscription in a cache of its own, fetched direct
//! (D4); `render` evaluates the groups' filters itself, over the model's nodes
//! and the cached ones, and writes the backend's configuration with each
//! group's nodes named one by one (D3); `update`, which cron runs every hour,
//! does both and reloads a running backend whose configuration changed; `use`
//! switches the proxy between sing-box and honk (sing-box-backend D2);
//! `status` prints what the proxy's page shows (proxy-page D2). It is a
//! command, not a daemon: one run, one request after another, and of the
//! runs that write, one at a time.

mod args;
mod backend;
mod command;
mod dns;
mod duration;
mod honk;
mod http;
mod link;
mod model;
mod net;
mod nodes;
mod output;
mod reality;
mod shadowsocks;
mod sing_box;
mod status;
mod stream;
mod subscription;
#[cfg(test)]
mod testing;
mod text;
mod uri;
mod vmess;
mod word;

use std::{env, process::ExitCode};

use orbyt_daemon::Daemon;

/// The command, as its records and messages name it.
const PROGRAM: Daemon = Daemon::new("orbyt-proxy", env!("CARGO_PKG_VERSION"), args::HELP);

fn main() -> ExitCode {
    PROGRAM.command(args::parse(env::args_os().skip(1)), |config| {
        command::run(&config)
    })
}
