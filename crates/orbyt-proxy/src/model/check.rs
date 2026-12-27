//! Checking the merged model: its files' text, read as what every backend
//! can do. A message says where it is, then what is wrong there.

mod dns;
mod group;
mod matcher;
mod reach;
mod read;
mod route;
mod source;

use std::{net::SocketAddr, time::Duration};

use self::read::{
    each, invalid, kept, placed, read, read_all, read_interval, read_names, read_url, read_word,
    required,
};
use super::{
    Api, General, Geodata, Model, ModelError,
    files::Files,
    raw::{RawApi, RawGeneral, RawModel},
};
use crate::text;

/// The shortest interval the health check may have.
const SHORTEST_CHECK_INTERVAL: Duration = Duration::from_secs(1);
/// The DNS port, which a resolver without one has.
const DNS_PORT: u16 = 53;

/// The model merged of `files`, checked whole.
pub(super) fn check(raw: RawModel, files: Files<'_>) -> Result<Model, ModelError> {
    let RawModel {
        general,
        subscription,
        node,
        group,
        route,
        dns,
        api,
        geodata,
    } = raw;
    let general = check_general(general)?;
    let subscription = subscription.into_inner();
    read_names("subscription", subscription.iter().map(|raw| &raw.name))?;
    let subscriptions = each(subscription, source::check_subscription)?;
    let nodes = placed(files, "node", node, source::check_node)?;
    let group = group.into_inner();
    let names = read_names("group", group.iter().map(|raw| &raw.name))?;
    let groups = each(group, |group| group::check(group, &names, &subscriptions))?;
    reach::check(&groups)?;
    Ok(Model {
        general,
        subscriptions,
        nodes,
        groups,
        route: route::check(route, files, &names)?,
        dns: dns::check(dns, files, &names)?,
        api: check_api(api)?,
        geodata: Geodata {
            via: group::read_way("geodata.via", geodata.via.as_deref(), &names)?,
        },
    })
}

fn check_general(raw: RawGeneral) -> Result<General, ModelError> {
    let RawGeneral {
        log_level,
        check_url,
        check_interval,
        bootstrap_resolver,
    } = raw;
    if let Some(url) = &check_url {
        read_url("general.check_url", url)?;
    }
    Ok(General {
        log_level: read_word("general.log_level", log_level.as_deref().unwrap_or("info"))?,
        check_url,
        check_interval: check_interval
            .map(|text| read_interval("general.check_interval", &text, SHORTEST_CHECK_INTERVAL))
            .transpose()?,
        bootstrap_resolver: bootstrap_resolver
            .map(|text| {
                read(
                    "general.bootstrap_resolver",
                    "address, or address and port",
                    &text,
                    resolver,
                )
            })
            .transpose()?,
    })
}

/// Parses a resolver IP address with an optional non-zero port (defaulting to 53).
fn resolver(text: &str) -> Option<SocketAddr> {
    text.parse::<SocketAddr>()
        .ok()
        .filter(|address| address.port() != 0)
        .or_else(|| {
            text.parse()
                .ok()
                .map(|address| SocketAddr::new(address, DNS_PORT))
        })
}

/// The API, unless no file says anything of it.
fn check_api(raw: RawApi) -> Result<Option<Api>, ModelError> {
    if raw == RawApi::default() {
        return Ok(None);
    }
    let RawApi {
        listen,
        secret,
        ui,
        allowed_hosts,
    } = raw;
    let listen = read(
        "api.listen",
        "address and port",
        &required("api.listen", listen)?,
        |text| {
            text.parse::<SocketAddr>()
                .ok()
                .filter(|address| address.port() != 0)
        },
    )?;
    let secret = required("api.secret", secret)?;
    if !text::is_secret(&secret) {
        return Err(invalid(
            "api.secret",
            format_args!(
                "at least {} printable characters, without blanks, quotes or backslashes",
                text::SHORTEST_SECRET
            ),
        ));
    }
    let allowed_hosts = read_all(
        "api.allowed_hosts",
        "name or address, with a port or without",
        allowed_hosts,
        kept(text::is_authority),
    )?;
    Ok(Some(Api {
        listen,
        secret,
        ui: ui.unwrap_or(false),
        allowed_hosts,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        model::{Policy, Target},
        testing::{self, DNS, assert_refused, refused},
        word::Word,
    };

    #[test]
    fn settings_left_out_have_their_defaults() {
        let model = testing::parse(&[
            r#"
            [[subscription]]
            name = "a"
            url = "https://a.example/s"

            [[subscription]]
            name = "b"
            url = "https://b.example/s"
            interval = "6h"

            [[group]]
            name = "proxy"
            "#,
            DNS,
        ])
        .unwrap();
        let intervals: Vec<_> = model
            .subscriptions
            .iter()
            .map(|subscription| subscription.interval)
            .collect();
        assert_eq!(
            intervals,
            [Duration::from_hours(24), Duration::from_hours(6)]
        );
        assert_eq!(model.groups.first().unwrap().policy, Policy::Selector);
        assert_eq!(model.general.log_level.as_str(), "info");
        assert_eq!(model.dns.last, "isp");
        assert_eq!(model.route.last, Target::Direct);
        assert_eq!(model.geodata.via, Target::Direct);
        assert!(model.api.is_none());
    }

    #[test]
    fn settings_values_are_checked() {
        let secret = "orbyt-test-native-api-token-0123456789";
        let hosts = format!(
            "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = {secret:?}\nallowed_hosts = \
             [\"https://proxy.example\"]\n"
        );
        let listen = format!("[api]\nlisten = \"localhost:9527\"\nsecret = {secret:?}\n");
        assert_refused(&[
            (
                "[general]\nlog_level = \"loud\"\n",
                "general.log_level: \"loud\" is none of error, warn, info, debug, trace",
            ),
            ("[general]\ncheck_interval = \"0s\"\n", "at least 1s"),
            ("[general]\ncheck_url = \"x\"\n", "general.check_url"),
            (
                "[general]\nbootstrap_resolver = \"dns.example\"\n",
                "no address",
            ),
            (
                "[general]\nbootstrap_resolver = \"223.5.5.5:0\"\n",
                "no address",
            ),
            (&listen, "api.listen"),
            (
                &format!("[api]\nlisten = \"127.0.0.1:0\"\nsecret = {secret:?}\n"),
                "api.listen",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"short\"\n",
                "api.secret",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"0123456789abcdef 0123\"\n",
                "api.secret",
            ),
            (&hosts, "api.allowed_hosts"),
            ("[geodata]\nvia = \"block\"\n", "lets nothing through"),
        ]);
    }

    #[test]
    fn a_refused_secret_is_not_said() {
        for (text, secret) in [
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"pass word\"\n",
                "pass word",
            ),
            ("[[node]]\nlink = \"pass@word\"\n", "pass@word"),
        ] {
            let error = refused(text);
            assert!(!error.contains(secret), "{error}");
        }
    }
}
