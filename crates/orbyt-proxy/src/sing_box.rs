//! sing-box's configuration, rendered from the model and the nodes
//! (sing-box-backend D6).
//!
//! The groups name their nodes one by one, as the engine selected them, as
//! honk's do. The firmware's part of the configuration, the TUN, the DNS
//! listener, the lifelines, the log's form and the cache, is a file of its own
//! that sing-box's service puts first (D4): what is here comes after it.

mod object;
mod outbound;

use std::iter;

use serde_json::{Value, json};

use self::object::Object;
use crate::{
    backend::Rendering,
    model::{
        Api, Dns, DnsRule, DnsScheme, DnsTarget, General, Group, Matcher, Model, Names, Policy,
        Ports, Route, Rule, Server, Target,
    },
    nodes::{self, Node},
    word::Word,
};

/// honk's own private networks, which `geoip = ["private"]` stands for with
/// either backend, as a rule-set of sing-box's package.
const PRIVATE: &str = "/usr/share/sing-box/private.json";
/// MetaCubeX's meta-rules-dat, whose `sing` branch has every list honk's
/// geodata has, as sing-box's binary rule-sets.
const GEODATA: &str = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo";
/// The HTTP client the rule-sets are fetched with.
const GEODATA_CLIENT: &str = "geodata";
/// The DNS server that resolves the outbounds' hosts.
const BOOTSTRAP: &str = "bootstrap";

/// A kind of list of meta-rules-dat. Closed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum List {
    Geosite,
    Geoip,
}

/// A rule-set: a list, by its kind and code.
#[derive(Debug, Clone, PartialEq, Eq)]
struct RuleSet {
    list: List,
    code: String,
}

/// The rule-sets the rules name, each once, in the order first named.
#[derive(Debug, Default)]
struct RuleSets(Vec<RuleSet>);

/// sing-box's configuration of `model`, with `nodes`.
pub(crate) fn render(model: &Model, nodes: &[Node]) -> Rendering {
    let (dialed, left_out) =
        nodes::dialed(nodes, |node| outbound::outbound(&node.name, &node.link));
    let groups: Vec<(&Group, Vec<String>)> = model
        .groups
        .iter()
        .map(|group| (group, choices(group, dialed.iter().map(|(node, _)| *node))))
        .collect();
    let is_block_chosen = groups
        .iter()
        .flat_map(|(_, choices)| choices)
        .any(|choice| choice == "block");
    let outbounds: Vec<Value> = iter::once(json!({ "type": "direct", "tag": "direct" }))
        .chain(dialed.into_iter().map(|(_, outbound)| outbound))
        .chain(
            groups
                .into_iter()
                .map(|(group, choices)| group_outbound(group, choices, &model.general).into()),
        )
        .chain(is_block_chosen.then(|| json!({ "type": "block", "tag": "block" })))
        .collect();
    let mut sets = RuleSets::default();
    let dns = dns(&model.dns, &model.general, &mut sets);
    let route = route(&model.route, &mut sets);
    let client = sets.is_any_remote().then(|| {
        Object::default()
            .with("tag", GEODATA_CLIENT)
            .with("detour", model.geodata.via.group())
    });
    let config = Object::default()
        .with("log", json!({ "level": model.general.log_level.as_str() }))
        .with("dns", dns)
        .with("outbounds", outbounds)
        .with("route", route.with("rule_set", sets.definitions()))
        .with("http_clients", Vec::from_iter(client))
        .with(
            "services",
            Vec::from_iter(model.api.as_ref().map(api_service)),
        );
    Rendering {
        text: format!("{:#}\n", Value::from(config)),
        left_out,
    }
}

/// What `group` chooses among: the nodes it takes of the ones sing-box
/// dials, then its other members. With none it stands for its fallback,
/// `block` unless it has one.
fn choices<'a>(group: &Group, nodes: impl Iterator<Item = &'a Node>) -> Vec<String> {
    let choices: Vec<String> = nodes::members(group, nodes)
        .into_iter()
        .map(str::to_owned)
        .chain(group.members.iter().map(ToString::to_string))
        .collect();
    if choices.is_empty() {
        vec![
            group
                .fallback
                .as_ref()
                .unwrap_or(&Target::Block)
                .to_string(),
        ]
    } else {
        choices
    }
}

/// The outbound of `group`, which chooses among `choices`.
fn group_outbound(group: &Group, choices: Vec<String>, general: &General) -> Object {
    let outbound = Object::of(group.policy.as_str()).with("tag", group.name.as_str());
    let outbound = match group.policy {
        Policy::UrlTest => outbound
            .with("url", general.check_url.as_deref())
            .with(
                "interval",
                general
                    .check_interval
                    .map(|interval| format!("{}s", interval.as_secs())),
            )
            .with("tolerance", group.tolerance),
        // A default that names no member now, a node of a subscription that
        // dropped it, is left to sing-box.
        Policy::Selector => outbound.with(
            "default",
            group.default.clone().filter(|name| choices.contains(name)),
        ),
    };
    outbound.with("outbounds", choices)
}

fn route(route: &Route, sets: &mut RuleSets) -> Object {
    // The destination's name is sniffed before the first rule that needs
    // it, as honk sniffs it. Rules before that decide on a new flow's first
    // packet, in pre-match, where `bypass` keeps a direct flow in the kernel
    // as honk's direct(must) does; later, a UDP flow's is still decided on
    // its first packet, a TCP flow's in sing-box, where `bypass` is `route`.
    let first_named = route.rules.iter().position(Rule::needs_name);
    let rules = route.rules.iter().enumerate().flat_map(|(index, rule)| {
        let sniff = (first_named == Some(index)).then(|| json!({ "action": "sniff" }));
        sniff.into_iter().chain([rule_object(rule, sets).into()])
    });
    let rules: Vec<Value> = rules.collect();
    // The rest goes to the final group; direct and block as a last rule
    // without conditions, so that pre-match decides them in the kernel too.
    let rest = match &route.last {
        Target::Group(_) => None,
        last @ (Target::Direct | Target::Block) => Some(action(last).into()),
    };
    Object::default()
        .with("final", route.last.group())
        .with("rules", rules.into_iter().chain(rest).collect::<Vec<_>>())
        .with("default_domain_resolver", BOOTSTRAP)
}

/// A routing rule: one default rule, or a logical one of several.
fn rule_object(rule: &Rule, sets: &mut RuleSets) -> Object {
    let mut parts = conjunction(&rule.when, sets);
    parts.extend(exceptions(&rule.unless, sets));
    let conditions = match <[Object; 1]>::try_from(parts) {
        Ok([only]) => only,
        Err(parts) => Object::of("logical")
            .with("mode", "and")
            .with("rules", parts),
    };
    conditions.and(action(&rule.to))
}

/// What a rule does with traffic `to` the target.
fn action(to: &Target) -> Object {
    let (action, outbound) = match to {
        Target::Direct => ("bypass", Some("direct")),
        Target::Block => ("reject", None),
        Target::Group(group) => ("route", Some(group.as_str())),
    };
    Object::default()
        .with("action", action)
        .with("outbound", outbound)
}

/// Default rules all of which match where `matcher` does. sing-box takes a
/// default rule's names and addresses as one category: a matcher that has
/// both takes two rules.
fn conjunction(matcher: &Matcher, sets: &mut RuleSets) -> Vec<Object> {
    let mut destinations = [
        destination(&matcher.name, &[], &[], sets),
        destination(&Names::default(), &matcher.ip, &matcher.geoip, sets),
    ]
    .into_iter()
    .filter(|destination| !destination.is_empty());
    let first = destinations.next().unwrap_or_default();
    let first = others(matcher).into_iter().fold(first, Object::and);
    iter::once(first).chain(destinations).collect()
}

/// Inverted default rules all of which match where nothing in `unless` does:
/// one for the destination, names and addresses alike, and one for each other
/// category.
fn exceptions(unless: &Matcher, sets: &mut RuleSets) -> Vec<Object> {
    iter::once(destination(&unless.name, &unless.ip, &unless.geoip, sets))
        .chain(others(unless))
        .filter(|category| !category.is_empty())
        .map(|category| category.with("invert", true))
        .collect()
}

/// The fields that match a destination, by its name or its address, the
/// lists of either as rule-sets.
fn destination(names: &Names, ip: &[String], geoip: &[String], sets: &mut RuleSets) -> Object {
    let geosite = names.geosite.iter().map(|code| (List::Geosite, code));
    let geoip = geoip.iter().map(|code| (List::Geoip, code));
    let tags: Vec<String> = geosite
        .chain(geoip)
        .map(|(list, code)| sets.tag(list, code))
        .collect();
    Object::default()
        .with("domain", names.domain.as_slice())
        .with("domain_suffix", names.domain_suffix.as_slice())
        .with("domain_keyword", names.domain_keyword.as_slice())
        .with("domain_regex", names.domain_regex.as_slice())
        .with("ip_cidr", ip)
        .with("rule_set", tags)
}

/// The fields of the categories beside the destination, each by itself.
fn others(matcher: &Matcher) -> [Object; 5] {
    [
        ports("port", &matcher.port),
        Object::default().with("source_ip_cidr", matcher.source_ip.as_slice()),
        ports("source_port", &matcher.source_port),
        Object::default().with("network", matcher.network.map(Word::as_str)),
        Object::default().with("process_name", matcher.process.as_slice()),
    ]
}

/// Ports as `key`, single ones, and ranges as `key_range`, `first:last`.
fn ports(key: &str, ports: &[Ports]) -> Object {
    let (single, ranges): (Vec<&Ports>, Vec<&Ports>) =
        ports.iter().partition(|ports| ports.first == ports.last);
    let single: Vec<u16> = single.iter().map(|ports| ports.first).collect();
    let ranges: Vec<String> = ranges
        .iter()
        .map(|ports| format!("{}:{}", ports.first, ports.last))
        .collect();
    Object::default()
        .with(key, single)
        .with(&format!("{key}_range"), ranges)
}

fn dns(dns: &Dns, general: &General, sets: &mut RuleSets) -> Object {
    let bootstrap = match general.bootstrap_resolver {
        Some(resolver) => Object::of("udp")
            .with("server", resolver.ip().to_string())
            .with("server_port", resolver.port()),
        // The router's own resolver, as honk's default is.
        None => Object::of("local"),
    };
    let servers = dns.servers.iter().map(server);
    let servers: Vec<Object> = servers.chain([bootstrap.with("tag", BOOTSTRAP)]).collect();
    let rules: Vec<Object> = dns.rules.iter().map(|rule| query(rule, sets)).collect();
    let strategy = dns
        .prefer
        .map(|prefer| format!("prefer_{}", prefer.as_str()));
    Object::default()
        .with("servers", servers)
        .with("rules", rules)
        .with("final", dns.last.as_str())
        .with("strategy", strategy)
}

/// A DNS server of the model as sing-box's typed one. UDP that falls back to
/// TCP is sing-box's `udp`, which asks again over TCP for an answer too long.
/// What has no detour goes direct: sing-box refuses `direct` as one.
fn server(server: &Server) -> Object {
    let address = &server.address;
    let kind = if address.scheme == DnsScheme::TcpUdp {
        DnsScheme::Udp
    } else {
        address.scheme
    };
    let tls = address
        .tls_server_name
        .as_ref()
        .map(|name| json!({ "enabled": true, "server_name": name }));
    Object::of(kind.as_str())
        .with("tag", server.name.as_str())
        .with("server", address.host.as_str())
        .with("server_port", address.port)
        .with("path", address.path.as_deref())
        .with("tls", tls)
        .with("detour", server.via.group())
}

/// A DNS rule: the queries it takes, and what it does with them.
fn query(rule: &DnsRule, sets: &mut RuleSets) -> Object {
    let types: Vec<String> = rule
        .types
        .iter()
        .map(|kind| kind.to_ascii_uppercase())
        .collect();
    let queries = destination(&rule.name, &[], &[], sets).with("query_type", types);
    match &rule.to {
        DnsTarget::Server(server) => queries
            .with("action", "route")
            .with("server", server.as_str()),
        // REFUSED, always: sing-box would drop queries instead once it has
        // refused 50 in 30 s, and clients ask for HTTPS records with every
        // name.
        DnsTarget::Reject => queries.with("action", "reject").with("no_drop", true),
    }
}

/// sing-box's own API (D8), gRPC and gRPC-Web, at the model's address and
/// with its token. Pages call it from the origins honk takes calls from: its
/// listener's, and each allowed host's through its TLS proxy; never from none,
/// which sing-box takes for every origin. Its dashboard is the firmware's copy
/// (D10), when the model asks for a web UI.
fn api_service(api: &Api) -> Value {
    let origins: Vec<String> = iter::once(format!("http://{}", api.listen))
        .chain(api.proxied_origins())
        .collect();
    json!({
        "type": "api",
        "listen": api.listen.ip().to_string(),
        "listen_port": api.listen.port(),
        "secret": api.secret,
        "access_control_allow_origin": origins,
        "dashboard": api.ui,
    })
}

impl List {
    const fn as_str(self) -> &'static str {
        match self {
            Self::Geosite => "geosite",
            Self::Geoip => "geoip",
        }
    }
}

impl RuleSet {
    /// What the rules call it.
    fn tag(&self) -> String {
        format!("{}-{}", self.list.as_str(), self.code)
    }

    /// Whether it is fetched: all but the private networks, which sing-box's
    /// package has.
    fn is_remote(&self) -> bool {
        self.list != List::Geoip || self.code != "private"
    }

    fn definition(&self) -> Value {
        if !self.is_remote() {
            return json!({
                "type": "local",
                "tag": self.tag(),
                "format": "source",
                "path": PRIVATE,
            });
        }
        json!({
            "type": "remote",
            "tag": self.tag(),
            "format": "binary",
            "url": format!("{GEODATA}/{}/{}.srs", self.list.as_str(), self.code),
            "http_client": GEODATA_CLIENT,
        })
    }
}

impl RuleSets {
    /// The tag of the rule-set of the `list` of `code`, noted.
    fn tag(&mut self, list: List, code: &str) -> String {
        let set = RuleSet {
            list,
            code: code.to_owned(),
        };
        let tag = set.tag();
        if !self.0.contains(&set) {
            self.0.push(set);
        }
        tag
    }

    fn is_any_remote(&self) -> bool {
        self.0.iter().any(RuleSet::is_remote)
    }

    fn definitions(&self) -> Vec<Value> {
        self.0.iter().map(RuleSet::definition).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        nodes::LeftOut,
        testing::{self, DNS},
    };

    fn rendered(text: &str, cached: &[(&str, Vec<String>)]) -> (Value, Vec<LeftOut>) {
        let model = testing::model(text);
        let nodes = nodes::assemble(&model, cached);
        let rendering = render(&model, &nodes);
        (
            serde_json::from_str(&rendering.text).unwrap(),
            rendering.left_out,
        )
    }

    #[test]
    fn groups_name_their_nodes_and_stand_for_their_fallback() {
        let model = format!(
            r#"
            [general]
            check_url = "https://cp.example/generate_204"
            check_interval = "30s"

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
            name = "jp"
            nodes = [{{ name = "JP" }}]

            [[group]]
            name = "proxy"
            members = ["hk", "jp", "direct"]
            default = "hk"

            [route]
            final = "proxy"
            {DNS}"#
        );
        let (config, left_out) = rendered(
            &model,
            &[(
                "a",
                vec![
                    "trojan://pw@1.example:443#HK 01".to_owned(),
                    "juicity://u:p@2.example:443#HK 02".to_owned(),
                ],
            )],
        );
        assert_eq!(
            left_out,
            [LeftOut {
                node: "HK 02".to_owned(),
                reason: "sing-box does not dial juicity://".to_owned()
            }]
        );
        let outbounds = config.get("outbounds").unwrap().as_array().unwrap();
        let tags: Vec<&str> = outbounds
            .iter()
            .map(|outbound| outbound.get("tag").unwrap().as_str().unwrap())
            .collect();
        assert_eq!(tags, ["direct", "HK 01", "hk", "jp", "proxy", "block"]);
        assert_eq!(
            outbounds.get(2).unwrap(),
            &json!({
                "type": "urltest", "tag": "hk", "outbounds": ["HK 01"],
                "url": "https://cp.example/generate_204", "interval": "30s", "tolerance": 80,
            })
        );
        assert_eq!(
            outbounds.get(3).unwrap(),
            &json!({ "type": "selector", "tag": "jp", "outbounds": ["block"] })
        );
        assert_eq!(
            outbounds.get(4).unwrap(),
            &json!({
                "type": "selector", "tag": "proxy", "outbounds": ["hk", "jp", "direct"],
                "default": "hk",
            })
        );
        assert_eq!(config.pointer("/route/final").unwrap(), "proxy");
    }

    #[test]
    fn rules_keep_their_meaning_and_order() {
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
            geoip = ["cn"]
            to = "block"

            [[route.rule]]
            port = [25]
            unless = {{ geoip = ["cn"], domain_keyword = ["mail"], source_port = [1] }}
            to = "direct"

            [[route.rule]]
            source_ip = ["10.0.0.23"]
            process = ["curl"]
            to = "direct"
            {DNS}"#
        );
        let (config, _) = rendered(&model, &[]);
        assert_eq!(
            config.pointer("/route/rules").unwrap(),
            &json!([
                {
                    "ip_cidr": ["10.0.0.0/8"], "rule_set": ["geoip-private"],
                    "action": "bypass", "outbound": "direct",
                },
                {
                    "network": "udp", "port": [123], "port_range": ["1000:2000"],
                    "action": "bypass", "outbound": "direct",
                },
                { "action": "sniff" },
                {
                    "type": "logical", "mode": "and",
                    "rules": [
                        { "domain_suffix": ["example.net"] },
                        { "rule_set": ["geoip-cn"] },
                    ],
                    "action": "reject",
                },
                {
                    "type": "logical", "mode": "and",
                    "rules": [
                        { "port": [25] },
                        { "domain_keyword": ["mail"], "rule_set": ["geoip-cn"], "invert": true },
                        { "source_port": [1], "invert": true },
                    ],
                    "action": "bypass", "outbound": "direct",
                },
                {
                    "source_ip_cidr": ["10.0.0.23"], "process_name": ["curl"],
                    "action": "bypass", "outbound": "direct",
                },
                { "action": "reject" },
            ])
        );
        assert_eq!(
            config.pointer("/route/rule_set").unwrap(),
            &json!([
                { "type": "local", "tag": "geoip-private", "format": "source", "path": PRIVATE },
                {
                    "type": "remote", "tag": "geoip-cn", "format": "binary",
                    "url": format!("{GEODATA}/geoip/cn.srs"), "http_client": "geodata",
                },
            ])
        );
        assert_eq!(
            config.get("http_clients").unwrap(),
            &json!([{ "tag": "geodata" }])
        );
        assert!(config.pointer("/route/final").is_none());
    }

    #[test]
    fn direct_rest_is_bypassed_in_the_kernel() {
        let (config, _) = rendered(DNS, &[]);
        assert_eq!(
            config.pointer("/route/rules").unwrap(),
            &json!([{ "action": "bypass", "outbound": "direct" }])
        );
        assert!(config.get("http_clients").is_none());
        assert!(config.pointer("/route/rule_set").is_none());
        assert_eq!(
            config.pointer("/route/default_domain_resolver").unwrap(),
            "bootstrap"
        );
    }

    #[test]
    fn dns_servers_are_typed() {
        let model = r#"
            [general]
            bootstrap_resolver = "223.5.5.5"

            [[group]]
            name = "proxy"

            [geodata]
            via = "proxy"

            [dns]
            prefer = "ipv4"
            final = "abroad"

            [[dns.server]]
            name = "local"
            address = "tcp+udp://223.5.5.5"

            [[dns.server]]
            name = "abroad"
            address = "https://1.1.1.1/dns-query?tls_server_name=cloudflare-dns.com"
            via = "proxy"

            [[dns.server]]
            name = "quad9"
            address = "tls://[2620:fe::fe]:853"

            [[dns.rule]]
            type = ["https"]
            to = "reject"

            [[dns.rule]]
            geosite = ["cn"]
            domain_suffix = ["example.cn"]
            type = ["a", "aaaa"]
            to = "local"
        "#;
        let (config, _) = rendered(model, &[]);
        assert_eq!(
            config.get("dns").unwrap(),
            &json!({
                "servers": [
                    { "type": "udp", "tag": "local", "server": "223.5.5.5" },
                    {
                        "type": "https", "tag": "abroad", "server": "1.1.1.1",
                        "path": "/dns-query", "detour": "proxy",
                        "tls": { "enabled": true, "server_name": "cloudflare-dns.com" },
                    },
                    { "type": "tls", "tag": "quad9", "server": "2620:fe::fe", "server_port": 853 },
                    { "type": "udp", "tag": "bootstrap", "server": "223.5.5.5", "server_port": 53 },
                ],
                "rules": [
                    { "query_type": ["HTTPS"], "action": "reject", "no_drop": true },
                    {
                        "domain_suffix": ["example.cn"], "rule_set": ["geosite-cn"],
                        "query_type": ["A", "AAAA"], "action": "route", "server": "local",
                    },
                ],
                "final": "abroad",
                "strategy": "prefer_ipv4",
            })
        );
        assert_eq!(
            config.get("http_clients").unwrap(),
            &json!([{ "tag": "geodata", "detour": "proxy" }])
        );
        assert_eq!(
            config.pointer("/route/rule_set/0/url").unwrap(),
            &format!("{GEODATA}/geosite/cn.srs")
        );
    }

    #[test]
    fn api_is_sing_box_s_own_with_its_token() {
        let model = format!(
            r#"
            [api]
            listen = "127.0.0.1:9527"
            secret = "orbyt-test-native-api-token-0123456789"
            ui = true
            allowed_hosts = ["proxy.example"]
            {DNS}"#
        );
        let (config, _) = rendered(&model, &[]);
        assert_eq!(
            config.get("services").unwrap(),
            &json!([{
                "type": "api",
                "listen": "127.0.0.1",
                "listen_port": 9527,
                "secret": "orbyt-test-native-api-token-0123456789",
                "access_control_allow_origin": ["http://127.0.0.1:9527", "https://proxy.example"],
                "dashboard": true,
            }])
        );
        assert!(config.get("experimental").is_none());
        let (config, _) = rendered(DNS, &[]);
        assert!(config.get("services").is_none());
        assert_eq!(config.pointer("/log/level").unwrap(), "info");
    }
}
