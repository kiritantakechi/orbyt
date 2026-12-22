//! honk's configuration, rendered from the model and the nodes
//! (proxy-engine D5).
//!
//! The groups name their nodes one by one, as the engine selected them: honk
//! gets no subscription of its own. The firmware's entry stays around the
//! file: the lifelines' rules before it, the interfaces, data directory, DNS
//! listener and the API's token mode after it (honk-router-traffic D2).

mod section;

use self::section::{Section, call, quoted};
use crate::{
    backend::Rendering,
    model::{
        Api, Dns, DnsRule, DnsTarget, General, Geodata, Group, IpVersion, Matcher, Model, Names,
        Route, Rule, Target,
    },
    nodes::{self, Node},
    word::Word,
};

/// The schemes honk dials (honk's nodes reference): any other rejects the
/// whole configuration, so a node of another is left out.
const SCHEMES: [&str; 12] = [
    "ss",
    "vmess",
    "vless",
    "trojan",
    "anytls",
    "hysteria2",
    "hysteria",
    "tuic",
    "juicity",
    "socks5",
    "socks4",
    "socks4a",
];
/// What the configuration says of itself.
const HEADER: &str = "\
# Written by orbyt-proxy from the model in /etc/orbyt-proxy and the
# subscriptions it fetched: edit the model instead (proxy-engine D5).
";

/// Why honk cannot dial a link.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
enum Unsupported {
    /// The scheme is none honk dials.
    #[error("honk does not dial {0}://")]
    Scheme(String),
    /// The link has a `->` in it.
    #[error("honk reads a link no further than a ->")]
    Arrow,
}

/// honk's configuration of `model`, with `nodes`.
pub(crate) fn render(model: &Model, nodes: &[Node]) -> Rendering {
    let (dialed, left_out) = nodes::dialed(nodes, |node| dialable(&node.link));
    let node = Section::new("node").with_lines(
        dialed
            .iter()
            .map(|(node, link)| format!("{}: {}", quoted(&node.name), quoted(link))),
    );
    let group = Section::new("group").with_sections(model.groups.iter().map(|group| {
        let nodes = dialed.iter().map(|(node, _)| *node);
        group_section(group, &nodes::members(group, nodes))
    }));
    let sections = [
        global(&model.general),
        node,
        group,
        dns(&model.dns),
        routing(&model.route),
        assets(&model.geodata),
        experimental(model.api.as_ref()),
    ];
    let text = sections
        .iter()
        .filter(|section| !section.is_empty())
        .fold(HEADER.to_owned(), |text, section| {
            format!("{text}\n{section}")
        });
    Rendering { text, left_out }
}

/// The link as honk takes it, `hy2://` as `hysteria2://`, which it is.
///
/// # Errors
///
/// When honk cannot take it: honk does not dial its scheme, or it has a
/// `->`, past which honk would read nothing.
fn dialable(link: &str) -> Result<String, Unsupported> {
    let (scheme, rest) = link.split_once("://").unwrap_or(("", link));
    let scheme = scheme.to_ascii_lowercase();
    let scheme = if scheme == "hy2" {
        "hysteria2"
    } else {
        &scheme
    };
    if !SCHEMES.contains(&scheme) {
        Err(Unsupported::Scheme(scheme.to_owned()))
    } else if link.contains("->") {
        Err(Unsupported::Arrow)
    } else {
        Ok(format!("{scheme}://{rest}"))
    }
}

fn global(general: &General) -> Section {
    Section::new("global")
        .with("log_level", [general.log_level.as_str()])
        // Rules see the destination's name whenever honk can sniff it, as
        // sing-box's do after its sniff action (D5).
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

/// A group, with `nodes` its members among the nodes honk dials.
fn group_section(group: &Group, nodes: &[&str]) -> Section {
    let (groups, outbounds): (Vec<&Target>, Vec<&Target>) = group
        .members
        .iter()
        .partition(|member| member.group().is_some());
    let named = nodes
        .iter()
        .map(quoted)
        .chain(outbounds.into_iter().map(ToString::to_string));
    // A default that names no member now, a node of a subscription that
    // dropped it, is left to the policy.
    let default = group.default.as_ref().filter(|default| {
        nodes.contains(&default.as_str())
            || group
                .members
                .iter()
                .any(|member| member.to_string() == **default)
    });
    Section::new(&group.name)
        .with("filter", call("name", named))
        .with("filter", call("group", groups.into_iter().map(quoted)))
        .with("policy", [group.policy.as_str()])
        .with("tolerance", group.tolerance)
        .with("default", default.map(quoted))
        // A group that has nothing to choose stands for its fallback, or
        // drops its traffic (block): honk drops a dead group's new flows
        // without one.
        .with("final", group.fallback.as_ref())
}

fn dns(dns: &Dns) -> Section {
    // honk routes an upstream without `-> direct` by its traffic rules.
    let upstream = dns.servers.iter().map(|server| {
        let address = quoted(&server.address);
        format!("{}: {address} -> {}", server.name, server.via)
    });
    let request = Section::new("request")
        .with_lines(dns.rules.iter().map(query))
        .with("fallback", [&dns.last]);
    Section::new("dns")
        .with(
            "ipversion_prefer",
            dns.prefer.map(|prefer| match prefer {
                IpVersion::V4 => 4,
                IpVersion::V6 => 6,
            }),
        )
        .with_sections([
            Section::new("upstream").with_lines(upstream),
            Section::new("routing").with_sections([request]),
        ])
}

/// A DNS rule: the queries it takes, and the server that answers them.
fn query(rule: &DnsRule) -> String {
    // `qname`'s suffix is one at a dot already.
    let names = names(&rule.name.domain, &rule.name.domain_suffix, &rule.name);
    let conditions = [call("qname", names), call("qtype", &rule.types)];
    let to = match &rule.to {
        DnsTarget::Server(name) => name,
        DnsTarget::Reject => "reject",
    };
    routed(conditions.into_iter().flatten(), to)
}

fn routing(route: &Route) -> Section {
    // Until a rule needs the destination's name, a rule decides as soon as
    // its addresses and ports do: one that sends direct is honk's
    // direct(must), which keeps the flow in the kernel, unsniffed. After
    // one, a name honk sniffs later may decide an earlier rule.
    let unnamed = route.rules.iter().take_while(|rule| !rule.needs_name());
    let decided = unnamed.count();
    let rules = route.rules.iter().enumerate().map(|(index, rule)| {
        let must = if index < decided && rule.to == Target::Direct {
            "(must)"
        } else {
            ""
        };
        routed(conditions(rule), &format!("{}{must}", rule.to))
    });
    Section::new("routing")
        .with_lines(rules)
        .with("fallback", [&route.last])
}

/// A rule of `conditions`, all of which it needs.
fn routed(conditions: impl Iterator<Item = String>, to: &str) -> String {
    let conditions = conditions.collect::<Vec<_>>().join(" && ");
    format!("{conditions} -> {to}")
}

/// The conditions of a routing rule: `when`'s, then `unless`'s negated.
fn conditions(rule: &Rule) -> impl Iterator<Item = String> {
    let unless = matchers(&rule.unless).map(|matcher| format!("!{matcher}"));
    matchers(&rule.when).chain(unless)
}

/// honk's matchers of `matcher`, one for each category it sets.
fn matchers(matcher: &Matcher) -> impl Iterator<Item = String> {
    // honk's `suffix:` compares raw text, so the model's suffix, a name or a
    // name below it, is the name itself and the suffix after a dot.
    let suffixes = &matcher.name.domain_suffix;
    let full = [matcher.name.domain.as_slice(), suffixes].concat();
    let below: Vec<String> = suffixes.iter().map(|name| format!(".{name}")).collect();
    // Addresses quoted: honk would read an IPv6 one's colons as a key's.
    let addresses = matcher.ip.iter().map(quoted);
    let source_addresses = matcher.source_ip.iter().map(quoted);
    [
        call("domain", names(&full, &below, &matcher.name)),
        call("dip", addresses.chain(keyed("geoip", &matcher.geoip))),
        call("dport", &matcher.port),
        call("sip", source_addresses),
        call("sport", &matcher.source_port),
        call("l4proto", matcher.network.map(Word::as_str)),
        call("pname", &matcher.process),
    ]
    .into_iter()
    .flatten()
}

/// The arguments of a matcher of names: `full` and `suffix` as honk compares
/// them, and the other kinds of `names`.
fn names<'a>(
    full: &'a [String],
    suffix: &'a [String],
    names: &'a Names,
) -> impl Iterator<Item = String> {
    [
        keyed("full", full),
        keyed("suffix", suffix),
        keyed("keyword", &names.domain_keyword),
        keyed("regex", &names.domain_regex),
        keyed("geosite", &names.geosite),
    ]
    .into_iter()
    .flatten()
}

/// Each of `values`, quoted, after `key: `.
fn keyed(key: &str, values: &[String]) -> impl Iterator<Item = String> {
    values
        .iter()
        .map(move |value| format!("{key}: {}", quoted(value)))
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
    use crate::{
        nodes::LeftOut,
        testing::{self, DNS},
    };

    fn rendered(text: &str, cached: &[(&str, Vec<String>)]) -> Rendering {
        let model = testing::model(text);
        let nodes = nodes::assemble(&model, cached);
        render(&model, &nodes)
    }

    /// The lines of `section`'s block in `text`, without their indent.
    fn section(text: &str, section: &str) -> Vec<String> {
        text.lines()
            .skip_while(|line| *line != format!("{section} {{"))
            .skip(1)
            .take_while(|line| *line != "}")
            .map(|line| line.trim().to_owned())
            .collect()
    }

    #[test]
    fn groups_name_their_nodes_one_by_one() {
        let model = format!(
            r#"
            [[subscription]]
            name = "a"
            url = "https://a.example/s"

            [[group]]
            name = "hk"
            policy = "urltest"
            tolerance = 80
            nodes = [{{ name = "HK" }}]
            fallback = "direct"

            [[group]]
            name = "proxy"
            members = ["hk", "direct"]
            default = "hk"
            {DNS}"#
        );
        let rendering = rendered(
            &model,
            &[(
                "a",
                vec![
                    "ss://x@1.example:1#HK 01".to_owned(),
                    "hy2://x@2.example:1#HK 02".to_owned(),
                    "ssr://x#HK 03".to_owned(),
                ],
            )],
        );
        assert_eq!(
            rendering.left_out,
            [LeftOut {
                node: "HK 03".to_owned(),
                reason: "honk does not dial ssr://".to_owned()
            }]
        );
        assert_eq!(
            section(&rendering.text, "node"),
            [
                "'HK 01': 'ss://x@1.example:1#HK 01'",
                "'HK 02': 'hysteria2://x@2.example:1#HK 02'"
            ]
        );
        assert_eq!(
            section(&rendering.text, "group"),
            [
                "hk {",
                "filter: name('HK 01', 'HK 02')",
                "policy: urltest",
                "tolerance: 80",
                "final: direct",
                "}",
                "proxy {",
                "filter: name(direct)",
                "filter: group('hk')",
                "policy: selector",
                "default: 'hk'",
                "}",
            ]
        );
    }

    #[test]
    fn rules_keep_their_categories_and_order() {
        let model = format!(
            r#"
            [route]
            final = "block"

            [[route.rule]]
            geoip = ["private"]
            ip = ["10.0.0.0/8"]
            to = "direct"

            [[route.rule]]
            network = "udp"
            port = [123, "1000-2000"]
            to = "direct"

            [[route.rule]]
            domain_suffix = ["example.net"]
            geosite = ["geolocation-!cn"]
            to = "block"

            [[route.rule]]
            port = [25]
            unless = {{ geoip = ["cn"], domain_keyword = ["mail"] }}
            to = "direct"

            [[route.rule]]
            source_ip = ["10.0.0.23"]
            process = ["curl"]
            to = "direct"
            {DNS}"#
        );
        assert_eq!(
            section(&rendered(&model, &[]).text, "routing"),
            [
                "dip('10.0.0.0/8', geoip: 'private') -> direct(must)",
                "dport(123, 1000-2000) && l4proto(udp) -> direct(must)",
                "domain(full: 'example.net', suffix: '.example.net', geosite: 'geolocation-!cn') -> block",
                "dport(25) && !domain(keyword: 'mail') && !dip(geoip: 'cn') -> direct",
                "sip('10.0.0.23') && pname(curl) -> direct",
                "fallback: block",
            ]
        );
    }

    #[test]
    fn dns_routes_queries_by_name_and_type() {
        let model = r#"
            [[group]]
            name = "proxy"

            [dns]
            prefer = "ipv4"
            final = "abroad"

            [[dns.server]]
            name = "local"
            address = "udp://223.5.5.5:53"

            [[dns.server]]
            name = "abroad"
            address = "https://1.1.1.1/dns-query"
            via = "proxy"

            [[dns.rule]]
            type = ["https"]
            to = "reject"

            [[dns.rule]]
            geosite = ["cn"]
            domain_suffix = ["example.cn"]
            type = ["a", "aaaa"]
            to = "local"
        "#;
        assert_eq!(
            section(&rendered(model, &[]).text, "dns"),
            [
                "ipversion_prefer: 4",
                "upstream {",
                "local: 'udp://223.5.5.5:53' -> direct",
                "abroad: 'https://1.1.1.1/dns-query' -> proxy",
                "}",
                "routing {",
                "request {",
                "qtype(https) -> reject",
                "qname(suffix: 'example.cn', geosite: 'cn') && qtype(a, aaaa) -> local",
                "fallback: abroad",
                "}",
                "}",
            ]
        );
    }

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
            section(&rendered(&model, &[]).text, "experimental"),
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
        let text = rendered(DNS, &[]).text;
        assert_eq!(
            section(&text, "global"),
            ["log_level: info", "dial_mode: domain++"]
        );
        assert!(!text.contains("node {"));
        assert!(!text.contains("group {"));
        assert!(!text.contains("experimental"));
        assert_eq!(section(&text, "routing"), ["fallback: direct"]);
    }
}
