//! `honk` (`.dae`) configuration renderer from the validated proxy model and
//! assembled nodes.
//!
//! Groups list their resolved node names explicitly so `honk` fetches no
//! subscriptions of its own. The `honk` init service wraps this rendered file
//! with the firmware's lifeline rules before it and interface bindings, data
//! directory, DNS listener, and token-only API settings after it.

mod dns;
mod entry;
mod group;
mod node;
mod relay;
mod route;
mod section;

use self::{
    entry::Entry,
    section::{Section, quoted},
};
use crate::{
    backend::Rendering,
    model::{Api, General, Geodata, Model},
    nodes::{Node, Unsupported},
    plan::{Dialer, Front, Plan},
    word::Word,
};

/// Banner placed at the top of the generated `/etc/honk/config.dae`.
const HEADER: &str = "\
# Written by orbyt-proxy from the proxy's model and the subscriptions it
# fetched: edit the model, in /etc/orbyt-proxy, instead.
";

/// Maximum total groups `honk` accepts in a single configuration.
const MOST_GROUPS: usize = 250;

/// `honk` dialer implementation: direct share links and chained group exits.
#[derive(Debug)]
struct Honk;

impl Dialer for Honk {
    type Dialed = Entry;

    /// Each relay node requires a dedicated `honk` group.
    fn most_relays(groups: usize) -> usize {
        MOST_GROUPS.saturating_sub(groups)
    }

    fn dial(link: &str) -> Result<Entry, Unsupported> {
        Entry::new(link)
    }

    fn relay(node: &Entry, fronts: &[Front<'_, Entry>]) -> Result<(), Unsupported> {
        relay::check(node, fronts)
    }
}

/// Renders `honk`'s configuration text and omitted-node report for `model` and `nodes`.
pub(crate) fn render(model: &Model, nodes: &[Node]) -> Rendering {
    let plan = Plan::new::<Honk>(model, nodes);
    let sections = [
        global(&model.general),
        node::section(&plan),
        group::section(&plan),
        dns::section(&model.dns),
        route::section(&model.route),
        assets(&model.geodata),
        experimental(model.api.as_ref()),
    ];
    let text = sections
        .iter()
        .filter(|section| !section.is_empty())
        .fold(HEADER.to_owned(), |text, section| {
            format!("{text}\n{section}")
        });
    Rendering {
        text,
        left_out: plan.left_out,
    }
}

fn global(general: &General) -> Section {
    Section::new("global")
        .with("log_level", [general.log_level.as_str()])
        // Expose sniffed destination domain names to routing rules, matching
        // `sing-box`'s `sniff` rule action.
        .with("dial_mode", ["domain++"])
        .with("tcp_check_url", general.check_url.as_ref().map(quoted))
        .with(
            "check_interval",
            general
                .check_interval
                .map(|interval| format!("{}s", interval.as_secs())),
        )
        .with("bootstrap_resolver", general.bootstrap_resolver.map(quoted))
}

fn assets(geodata: &Geodata) -> Section {
    Section::new("assets").with_sections([Section::new("geodata").with("route", [&geodata.via])])
}

fn experimental(api: Option<&Api>) -> Section {
    Section::new("experimental").with_sections(api.map(|api| {
        // A proxied page's origin needs its own entry: honk takes the
        // plain-HTTP origin of its listener alone by itself.
        let origins = api.proxied_origins().map(quoted);
        Section::new("native_api")
            .with("enabled", [true])
            .with("listen", [quoted(api.listen)])
            .with("secret", [quoted(&api.secret)])
            .with("ui", api.ui.then_some("'embedded'"))
            .with("allowed_hosts", api.allowed_hosts.iter().map(quoted))
            .with("allow_origins", origins)
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::{self, DNS};

    #[test]
    fn api_is_in_token_mode() {
        let model = format!(
            r#"
            [api]
            listen = "0.0.0.0:9527"
            secret = "orbyt-test-native-api-token-0123456789"
            ui = true
            allowed_hosts = ["proxy.example", "proxy.example:8443"]
            {DNS}"#
        );
        assert_eq!(
            experimental(testing::model(&model).api.as_ref()).unindented(),
            [
                "native_api {",
                "enabled: true",
                "listen: '0.0.0.0:9527'",
                "secret: 'orbyt-test-native-api-token-0123456789'",
                "ui: 'embedded'",
                "allowed_hosts: 'proxy.example', 'proxy.example:8443'",
                "allow_origins: 'https://proxy.example', 'https://proxy.example:8443'",
                "}",
            ]
        );
    }

    #[test]
    fn settings_left_to_honk_are_not_written() {
        let model = testing::model(DNS);
        assert_eq!(
            global(&model.general).unindented(),
            ["log_level: info", "dial_mode: domain++"]
        );
        let text = render(&model, &[]).text;
        for section in ["global", "dns", "routing", "assets"] {
            assert!(text.contains(&format!("\n{section} {{")), "{section}");
        }
        for section in ["node", "group", "experimental"] {
            assert!(!text.contains(&format!("\n{section} {{")), "{section}");
        }
    }
}
