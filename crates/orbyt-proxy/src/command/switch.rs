//! The switch of the backend: a state to reach, whatever the services are in.

use std::{
    iter,
    path::Path,
    process::{Command as Process, Stdio},
};

use super::{Failure, SELECTION, execute, is_installed, service, write};
use crate::{backend::Backend, model::Model, subscription::Cache, word::Word as _};

/// A backend's service as it is now.
#[derive(Debug, Clone, Copy)]
struct Service {
    backend: Backend,
    /// Whether it starts at boot.
    is_enabled: bool,
    /// Whether it was started and not stopped since: procd starts again one
    /// that ended by itself.
    is_started: bool,
}

impl Service {
    fn of(backend: Backend) -> Result<Self, Failure> {
        let is = |question: &'static str| {
            Process::new(backend.service())
                .arg(question)
                .stdout(Stdio::null())
                .status()
                .map(|status| status.success())
                .map_err(|source| Failure::Service {
                    service: backend.service(),
                    action: question,
                    source,
                })
        };
        Ok(Self {
            backend,
            is_enabled: is("enabled")?,
            is_started: is("started")?,
        })
    }
}

/// Makes `to` the proxy's backend: renders its configuration from the model,
/// which its check must pass, selects it, and then brings the services to
/// where it alone runs the proxy (sing-box-backend D2). A backend that is not
/// selected refuses to start, so the selection comes first. What a switch cut
/// short has left undone, the next does.
pub(super) fn run(model: &Model, cache: &Cache, to: Backend) -> Result<(), Failure> {
    if !is_installed(to) {
        return Err(Failure::NotInstalled(to));
    }
    write(model, cache, to, Path::new(to.configuration()))?;
    let selection = format!("{SELECTION}={to}");
    execute("uci", ["set", &selection])
        .and_then(|()| execute("uci", ["commit", "orbyt-proxy"]))
        .map_err(|error| Failure::Switch(to, error))?;
    let services = Backend::ALL
        .iter()
        .copied()
        .filter(|&backend| is_installed(backend))
        .map(Service::of)
        .collect::<Result<Vec<_>, _>>()?;
    for (backend, action) in handover(to, &services) {
        service(backend, action)?;
    }
    let is_on = services.iter().any(|service| service.is_started);
    let state = if is_on { "on" } else { "off, as it was" };
    log::info!("{to} is the proxy's backend; the proxy is {state}");
    Ok(())
}

/// The steps that hand the proxy to `to` from whichever of `services` have it:
/// `to` starts at boot if any does, and is started if any is, and no other is
/// either. A router that restarts between two of them has a backend that
/// starts.
fn handover(to: Backend, services: &[Service]) -> Vec<(Backend, &'static str)> {
    let others = services.iter().filter(|service| service.backend != to);
    let off = others.flat_map(|service| {
        [
            service.is_started.then_some((service.backend, "stop")),
            service.is_enabled.then_some((service.backend, "disable")),
        ]
    });
    let is_enabled = services.iter().any(|service| service.is_enabled);
    let is_started = services.iter().any(|service| service.is_started);
    iter::once(is_enabled.then_some((to, "enable")))
        .chain(off)
        .chain([is_started.then_some((to, "start"))])
        .flatten()
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The steps to honk, with sing-box's service and honk's as they are.
    fn to_honk(sing_box: (bool, bool), honk: (bool, bool)) -> Vec<String> {
        let service = |backend, (is_enabled, is_started)| Service {
            backend,
            is_enabled,
            is_started,
        };
        let services = [
            service(Backend::SingBox, sing_box),
            service(Backend::Honk, honk),
        ];
        handover(Backend::Honk, &services)
            .iter()
            .map(|(backend, action)| format!("{backend} {action}"))
            .collect()
    }

    #[test]
    fn a_switch_hands_over_what_the_proxy_had() {
        const OFF: (bool, bool) = (false, false);
        for (sing_box, honk, steps) in [
            (OFF, OFF, &[][..]),
            (
                (true, true),
                OFF,
                &[
                    "honk enable",
                    "sing-box stop",
                    "sing-box disable",
                    "honk start",
                ][..],
            ),
            // Started by hand, and stopped by hand.
            ((false, true), OFF, &["sing-box stop", "honk start"][..]),
            ((true, false), OFF, &["honk enable", "sing-box disable"][..]),
            // A switch cut short, whether or not the router restarted.
            (
                (true, true),
                (true, false),
                &[
                    "honk enable",
                    "sing-box stop",
                    "sing-box disable",
                    "honk start",
                ][..],
            ),
            (
                (true, false),
                (true, true),
                &["honk enable", "sing-box disable", "honk start"][..],
            ),
            // No switch: honk is the backend already.
            (OFF, (true, true), &["honk enable", "honk start"][..]),
        ] {
            assert_eq!(to_honk(sing_box, honk), steps, "{sing_box:?}, {honk:?}");
        }
    }
}
