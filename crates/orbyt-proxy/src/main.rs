//! `orbyt-proxy`: validates the proxy model, fetches subscriptions, and renders
//! `sing-box` or `honk` backend configurations.
//!
//! The model consists of every `*.toml` file in one directory, merged in
//! lexicographic name order: subscriptions, local nodes, selector/urltest
//! groups, routing rules, DNS servers/rules, and backend API settings. `fetch`
//! downloads due subscriptions directly (bypassing proxy routing via packet
//! mark) and retains each subscription's last known-good copy in a root-only
//! cache; `render` evaluates group filters across local and cached nodes and
//! writes the selected backend's configuration after validating it with the
//! backend's own check; `update` (invoked hourly by `cron`) runs both and
//! reloads a running backend; `use` switches the active backend between
//! `sing-box` and `honk`; and `status` emits sanitized JSON for the LuCI status
//! page. Mutating commands serialize through `/var/run/orbyt-proxy.lock`.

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
mod plan;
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

/// Binary metadata used for CLI output and log prefixes.
const PROGRAM: Daemon = Daemon::new("orbyt-proxy", env!("CARGO_PKG_VERSION"), args::HELP);

fn main() -> ExitCode {
    PROGRAM.command(args::parse(env::args_os().skip(1)), |config| {
        command::run(&config)
    })
}
