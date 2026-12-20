//! honk's configuration, rendered from the model and the nodes
//! (proxy-engine D5).
//!
//! The groups name their nodes one by one, as the engine selected them: honk
//! gets no subscription of its own. The firmware's entry stays around the
//! file: the lifelines' rules before it, the interfaces, data directory, DNS
//! listener and the API's token mode after it (honk-router-traffic D2).

use std::fmt::Write as _;

use crate::{
    backend::{LeftOut, Rendering},
    model::{DnsTarget, IpVersion, Matcher, Model, Names, Network, Policy, Ports, Target},
    nodes::{self, Node},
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

/// The link as honk takes it: `hy2://` as `hysteria2://`, which it is; the
/// reason when honk cannot take it: a scheme honk does not dial, or a `->`,
/// past which honk would read nothing.
fn dialable(link: &str) -> Result<String, String> {
    let (scheme, rest) = link.split_once("://").unwrap_or(("", link));
    let scheme = scheme.to_ascii_lowercase();
    let scheme = if scheme == "hy2" {
        "hysteria2"
    } else {
        scheme.as_str()
    };
    if !SCHEMES.contains(&scheme) {
        Err(format!("honk does not dial {scheme}://"))
    } else if link.contains("->") {
        Err("honk reads a link no further than a ->".to_owned())
    } else {
        Ok(format!("{scheme}://{rest}"))
    }
}

/// honk's configuration of `model`, with `nodes`.
pub(crate) fn render(model: &Model, nodes: &[Node]) -> Rendering {
    let (kept, left_out): (Vec<(Node, String)>, Vec<LeftOut>) = nodes.iter().fold(
        (Vec::new(), Vec::new()),
        |(mut kept, mut left_out), node| {
            match dialable(&node.link) {
                Ok(link) => kept.push((node.clone(), link)),
                Err(reason) => left_out.push(LeftOut {
                    node: node.name.clone(),
                    reason,
                }),
            }
            (kept, left_out)
        },
    );
    let dialed: Vec<Node> = kept.iter().map(|(node, _)| node.clone()).collect();
    let mut text = String::from(
        "# Written by orbyt-proxy from the model in /etc/orbyt-proxy and the\n\
         # subscriptions it fetched: edit the model instead (proxy-engine D5).\n",
    );
    global(&mut text, model);
    if !kept.is_empty() {
        text.push_str("\nnode {\n");
        for (node, link) in &kept {
            let _ = writeln!(text, "    {}: {}", quoted(&node.name), quoted(link));
        }
        text.push_str("}\n");
    }
    groups(&mut text, model, &dialed);
    dns(&mut text, model);
    routing(&mut text, model);
    let _ = write!(
        text,
        "\nassets {{\n    geodata {{\n        route: {}\n    }}\n}}\n",
        model.geodata.via
    );
    api(&mut text, model);
    Rendering { text, left_out }
}

/// `value` between single quotes, which the model's checks and the nodes'
/// names keep out of it.
fn quoted(value: &str) -> String {
    format!("'{value}'")
}

/// The values, quoted, after `key: `, comma-separated.
fn keyed(key: &str, values: &[String]) -> impl Iterator<Item = String> {
    values
        .iter()
        .map(move |value| format!("{key}: {}", quoted(value)))
}

fn global(text: &mut String, model: &Model) {
    let general = &model.general;
    text.push_str("\nglobal {\n");
    let _ = writeln!(text, "    log_level: {}", general.log_level.as_str());
    // Rules see the destination's name whenever honk can sniff it, as
    // sing-box's do after its sniff action (D5).
    text.push_str("    dial_mode: domain++\n");
    if let Some(url) = &general.check_url {
        let _ = writeln!(text, "    tcp_check_url: {}", quoted(url));
    }
    if let Some(interval) = general.check_interval {
        let _ = writeln!(text, "    check_interval: {}s", interval.as_secs());
    }
    if let Some(resolver) = general.bootstrap_resolver {
        let _ = writeln!(
            text,
            "    bootstrap_resolver: {}",
            quoted(&resolver.to_string())
        );
    }
    text.push_str("}\n");
}

fn groups(text: &mut String, model: &Model, nodes: &[Node]) {
    if model.groups.is_empty() {
        return;
    }
    text.push_str("\ngroup {\n");
    for group in &model.groups {
        let members = nodes::members(group, nodes);
        let _ = writeln!(text, "    {} {{", group.name);
        let names: Vec<String> = members
            .iter()
            .map(|node| quoted(&node.name))
            .chain(
                group
                    .members
                    .iter()
                    .filter(|member| member.group().is_none())
                    .map(ToString::to_string),
            )
            .collect();
        if !names.is_empty() {
            let _ = writeln!(text, "        filter: name({})", names.join(", "));
        }
        let nested: Vec<String> = group
            .members
            .iter()
            .filter_map(Target::group)
            .map(quoted)
            .collect();
        if !nested.is_empty() {
            let _ = writeln!(text, "        filter: group({})", nested.join(", "));
        }
        let policy = match group.policy {
            Policy::UrlTest => "urltest",
            Policy::Selector => "selector",
        };
        let _ = writeln!(text, "        policy: {policy}");
        if let Some(tolerance) = group.tolerance {
            let _ = writeln!(text, "        tolerance: {tolerance}");
        }
        // A default that names no member now, a node of a subscription
        // that dropped it, is left to the policy.
        let default = group.default.as_ref().filter(|default| {
            members.iter().any(|node| node.name == **default)
                || group
                    .members
                    .iter()
                    .any(|member| member.to_string() == **default)
        });
        if let Some(default) = default {
            let _ = writeln!(text, "        default: {}", quoted(default));
        }
        // A group that has nothing to choose stands for its fallback, or
        // drops its traffic (block): honk drops a dead group's new flows
        // without one.
        if let Some(fallback) = &group.fallback {
            let _ = writeln!(text, "        final: {fallback}");
        }
        text.push_str("    }\n");
    }
    text.push_str("}\n");
}

/// The conditions of a routing rule: `when`'s, then `unless`'s negated.
fn conditions(when: &Matcher, unless: &Matcher) -> Vec<String> {
    let positive = matchers(when).into_iter();
    let negative = matchers(unless)
        .into_iter()
        .map(|matcher| format!("!{matcher}"));
    positive.chain(negative).collect()
}

/// honk's matchers of `matcher`, one per category.
fn matchers(matcher: &Matcher) -> Vec<String> {
    let mut found = Vec::new();
    let names = route_names(&matcher.name);
    if !names.is_empty() {
        found.push(format!("domain({})", names.join(", ")));
    }
    // Addresses quoted: honk would read an IPv6 one's colons as a key's.
    let addresses: Vec<String> = matcher
        .ip
        .iter()
        .map(|ip| quoted(ip))
        .chain(keyed("geoip", &matcher.geoip))
        .collect();
    if !addresses.is_empty() {
        found.push(format!("dip({})", addresses.join(", ")));
    }
    let ports = |ports: &[Ports]| {
        ports
            .iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>()
            .join(", ")
    };
    if !matcher.port.is_empty() {
        found.push(format!("dport({})", ports(&matcher.port)));
    }
    if !matcher.source_ip.is_empty() {
        let addresses: Vec<String> = matcher.source_ip.iter().map(|ip| quoted(ip)).collect();
        found.push(format!("sip({})", addresses.join(", ")));
    }
    if !matcher.source_port.is_empty() {
        found.push(format!("sport({})", ports(&matcher.source_port)));
    }
    if let Some(network) = matcher.network {
        found.push(format!(
            "l4proto({})",
            match network {
                Network::Tcp => "tcp",
                Network::Udp => "udp",
            }
        ));
    }
    if !matcher.process.is_empty() {
        found.push(format!("pname({})", matcher.process.join(", ")));
    }
    found
}

/// A routing rule's names. honk's `suffix:` compares raw text, so the
/// model's suffix, a name or a name below it, is the name itself and the
/// suffix after a dot.
fn route_names(names: &Names) -> Vec<String> {
    let full = names
        .domain
        .iter()
        .chain(&names.domain_suffix)
        .map(|name| format!("full: {}", quoted(name)));
    let suffix = names
        .domain_suffix
        .iter()
        .map(|name| format!("suffix: {}", quoted(&format!(".{name}"))));
    full.chain(suffix)
        .chain(keyed("keyword", &names.domain_keyword))
        .chain(keyed("regex", &names.domain_regex))
        .chain(keyed("geosite", &names.geosite))
        .collect()
}

/// A DNS rule's names: `qname`'s suffix is one at a dot already.
fn query_names(names: &Names) -> Vec<String> {
    keyed("full", &names.domain)
        .chain(keyed("suffix", &names.domain_suffix))
        .chain(keyed("keyword", &names.domain_keyword))
        .chain(keyed("regex", &names.domain_regex))
        .chain(keyed("geosite", &names.geosite))
        .collect()
}

fn routing(text: &mut String, model: &Model) {
    text.push_str("\nrouting {\n");
    // Until a rule needs the destination's name, a rule decides as soon as
    // its addresses and ports do: one that sends direct is honk's
    // direct(must), which keeps the flow in the kernel, unsniffed. After
    // one, a name honk sniffs later may decide an earlier rule.
    let mut named = false;
    for rule in &model.route.rules {
        named = named || !rule.when.name.is_empty() || !rule.unless.name.is_empty();
        let must = if !named && rule.to == Target::Direct {
            "(must)"
        } else {
            ""
        };
        let _ = writeln!(
            text,
            "    {} -> {}{must}",
            conditions(&rule.when, &rule.unless).join(" && "),
            rule.to
        );
    }
    let _ = writeln!(text, "    fallback: {}", model.route.last);
    text.push_str("}\n");
}

fn dns(text: &mut String, model: &Model) {
    let dns = &model.dns;
    text.push_str("\ndns {\n");
    match dns.prefer {
        Some(IpVersion::V4) => text.push_str("    ipversion_prefer: 4\n"),
        Some(IpVersion::V6) => text.push_str("    ipversion_prefer: 6\n"),
        None => {}
    }
    text.push_str("    upstream {\n");
    // honk routes an upstream without `-> direct` by its traffic rules.
    for server in &dns.servers {
        let _ = writeln!(
            text,
            "        {}: {} -> {}",
            server.name,
            quoted(&server.address.to_string()),
            server.via
        );
    }
    text.push_str("    }\n    routing {\n        request {\n");
    for rule in &dns.rules {
        let names = query_names(&rule.name);
        let conditions = (!names.is_empty())
            .then(|| format!("qname({})", names.join(", ")))
            .into_iter()
            .chain((!rule.types.is_empty()).then(|| format!("qtype({})", rule.types.join(", "))));
        let to = match &rule.to {
            DnsTarget::Server(name) => name.as_str(),
            DnsTarget::Reject => "reject",
        };
        let _ = writeln!(
            text,
            "            {} -> {to}",
            conditions.collect::<Vec<_>>().join(" && ")
        );
    }
    let _ = writeln!(text, "            fallback: {}", dns.last);
    text.push_str("        }\n    }\n}\n");
}

fn api(text: &mut String, model: &Model) {
    let Some(api) = &model.api else {
        return;
    };
    text.push_str("\nexperimental {\n    native_api {\n        enabled: true\n");
    let _ = writeln!(text, "        listen: {}", quoted(&api.listen.to_string()));
    let _ = writeln!(text, "        secret: {}", quoted(&api.secret));
    if api.ui {
        text.push_str("        ui: 'embedded'\n");
    }
    // A proxied page's origin needs its own entry: honk takes the plain-HTTP
    // origin of its listener alone by itself.
    if !api.allowed_hosts.is_empty() {
        let hosts: Vec<String> = api.allowed_hosts.iter().map(|host| quoted(host)).collect();
        let origins: Vec<String> = api
            .proxied_origins()
            .map(|origin| quoted(&origin))
            .collect();
        let _ = writeln!(text, "        allowed_hosts: {}", hosts.join(", "));
        let _ = writeln!(text, "        allow_origins: {}", origins.join(", "));
    }
    text.push_str("    }\n}\n");
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;

    use super::*;
    use crate::{model, nodes};

    fn rendered(text: &str, cached: &[(&str, Vec<String>)]) -> Rendering {
        let model = model::parse(&[(PathBuf::from("test.toml"), text.to_owned())]).unwrap();
        let nodes = nodes::assemble(&model, cached);
        render(&model, &nodes)
    }

    const DNS: &str = r#"
        [[dns.server]]
        name = "isp"
        address = "udp://203.0.113.53:53"
    "#;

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
