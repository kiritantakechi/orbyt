//! sing-box's configuration, rendered from the model and the nodes
//! (sing-box-backend D6).
//!
//! The groups name their nodes one by one, as the engine selected them, as
//! honk's do. The firmware's part of the configuration, the TUN, the DNS
//! listener, the lifelines, the log's form and the cache, is a file of its own
//! that sing-box's service puts first (D4): what is here comes after it.

mod outbound;

use std::iter;

use serde_json::{Map, Value, json};

use crate::{
    backend::{LeftOut, Rendering},
    model::{
        Api, DnsScheme, DnsTarget, IpVersion, Matcher, Model, Names, Network, Policy, Ports,
        Server, Target,
    },
    nodes::{self, Node},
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

/// sing-box's configuration of `model`, with `nodes`.
pub(crate) fn render(model: &Model, nodes: &[Node]) -> Rendering {
    let (dialed, left_out) = nodes.iter().fold(
        (Vec::new(), Vec::new()),
        |(mut dialed, mut left_out), node| {
            match outbound::outbound(&node.name, &node.link) {
                Ok(outbound) => dialed.push((node.clone(), outbound)),
                Err(reason) => left_out.push(LeftOut {
                    node: node.name.clone(),
                    reason: reason.to_string(),
                }),
            }
            (dialed, left_out)
        },
    );
    let (nodes, node_outbounds): (Vec<Node>, Vec<Value>) = dialed.into_iter().unzip();
    let groups = groups(model, &nodes);
    let blocks = groups.iter().any(|group| {
        group
            .get("outbounds")
            .and_then(Value::as_array)
            .is_some_and(|members| members.iter().any(|member| member == "block"))
    });
    let outbounds: Vec<Value> = [json!({ "type": "direct", "tag": "direct" })]
        .into_iter()
        .chain(node_outbounds)
        .chain(groups)
        .chain(blocks.then(|| json!({ "type": "block", "tag": "block" })))
        .collect();
    let mut sets = RuleSets::default();
    let mut config = Map::new();
    config.insert(
        "log".to_owned(),
        json!({ "level": model.general.log_level.as_str() }),
    );
    config.insert("dns".to_owned(), dns(model, &mut sets));
    config.insert("outbounds".to_owned(), Value::from(outbounds));
    let mut route = route(model, &mut sets);
    let remote = sets.remote();
    let rule_sets = sets.into_values();
    if !rule_sets.is_empty() {
        route.insert("rule_set".to_owned(), Value::from(rule_sets));
    }
    config.insert("route".to_owned(), Value::Object(route));
    if remote {
        let mut client = Map::new();
        client.insert("tag".to_owned(), Value::from(GEODATA_CLIENT));
        detour(&mut client, &model.geodata.via);
        config.insert(
            "http_clients".to_owned(),
            Value::from(vec![Value::Object(client)]),
        );
    }
    if let Some(api) = &model.api {
        config.insert("services".to_owned(), json!([api_service(api)]));
    }
    Rendering {
        text: format!("{:#}\n", Value::Object(config)),
        left_out,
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

/// `detour` set to `via` unless it is `direct`, which sing-box refuses as a
/// detour: what has none goes direct.
fn detour(map: &mut Map<String, Value>, via: &Target) {
    if let Some(group) = via.group() {
        map.insert("detour".to_owned(), Value::from(group));
    }
}

/// The groups' outbounds, each naming its members: the nodes it selected
/// that sing-box dials, then its groups, `direct` and `block`. A group with
/// none stands for its fallback, `block` unless it has one.
fn groups(model: &Model, nodes: &[Node]) -> Vec<Value> {
    model
        .groups
        .iter()
        .map(|group| {
            let members: Vec<String> = nodes::members(group, nodes)
                .into_iter()
                .map(|node| node.name.clone())
                .chain(group.members.iter().map(ToString::to_string))
                .collect();
            let members = if members.is_empty() {
                vec![
                    group
                        .fallback
                        .as_ref()
                        .map_or_else(|| "block".to_owned(), ToString::to_string),
                ]
            } else {
                members
            };
            let mut map = Map::new();
            map.insert("tag".to_owned(), Value::from(group.name.as_str()));
            match group.policy {
                Policy::UrlTest => {
                    map.insert("type".to_owned(), Value::from("urltest"));
                    if let Some(url) = &model.general.check_url {
                        map.insert("url".to_owned(), Value::from(url.as_str()));
                    }
                    if let Some(interval) = model.general.check_interval {
                        map.insert(
                            "interval".to_owned(),
                            Value::from(format!("{}s", interval.as_secs())),
                        );
                    }
                    if let Some(tolerance) = group.tolerance {
                        map.insert("tolerance".to_owned(), Value::from(tolerance));
                    }
                }
                Policy::Selector => {
                    map.insert("type".to_owned(), Value::from("selector"));
                    // A default that names no member now, a node of a
                    // subscription that dropped it, is left to sing-box.
                    if let Some(default) = group
                        .default
                        .as_ref()
                        .filter(|default| members.contains(default))
                    {
                        map.insert("default".to_owned(), Value::from(default.as_str()));
                    }
                }
            }
            map.insert("outbounds".to_owned(), Value::from(members));
            Value::Object(map)
        })
        .collect()
}

fn route(model: &Model, sets: &mut RuleSets) -> Map<String, Value> {
    // The destination's name is sniffed before the first rule that needs
    // it, as honk sniffs it. Rules before that decide on a new flow's first
    // packet, in pre-match, where `bypass` keeps a direct flow in the kernel
    // as honk's direct(must) does; later, a UDP flow's is still decided on
    // its first packet, a TCP flow's in sing-box, where `bypass` is `route`.
    let mut sniffed = false;
    let mut rules = Vec::new();
    for rule in &model.route.rules {
        let named = !(rule.when.name.is_empty() && rule.unless.name.is_empty());
        if named && !sniffed {
            rules.push(json!({ "action": "sniff" }));
            sniffed = true;
        }
        let parts: Vec<Map<String, Value>> = conjunction(&rule.when, sets)
            .into_iter()
            .chain(exceptions(&rule.unless, sets))
            .collect();
        let mut map = match <[_; 1]>::try_from(parts) {
            Ok([only]) => only,
            Err(parts) => {
                let mut logical = Map::new();
                logical.insert("type".to_owned(), Value::from("logical"));
                logical.insert("mode".to_owned(), Value::from("and"));
                logical.insert(
                    "rules".to_owned(),
                    Value::from(parts.into_iter().map(Value::Object).collect::<Vec<_>>()),
                );
                logical
            }
        };
        action(&mut map, &rule.to);
        rules.push(Value::Object(map));
    }
    let mut route = Map::new();
    // The rest goes to the final group; direct and block as a last rule
    // without conditions, so that pre-match decides them in the kernel too.
    match &model.route.last {
        Target::Group(group) => {
            route.insert("final".to_owned(), Value::from(group.as_str()));
        }
        last @ (Target::Direct | Target::Block) => {
            let mut map = Map::new();
            action(&mut map, last);
            rules.push(Value::Object(map));
        }
    }
    route.insert("rules".to_owned(), Value::from(rules));
    route.insert("default_domain_resolver".to_owned(), Value::from(BOOTSTRAP));
    route
}

/// The rule's action for traffic `to` the target.
fn action(map: &mut Map<String, Value>, to: &Target) {
    let (action, outbound) = match to {
        Target::Direct => ("bypass", Some("direct")),
        Target::Block => ("reject", None),
        Target::Group(group) => ("route", Some(group.as_str())),
    };
    map.insert("action".to_owned(), Value::from(action));
    if let Some(outbound) = outbound {
        map.insert("outbound".to_owned(), Value::from(outbound));
    }
}

/// Default rules all of which match where `matcher` does. sing-box matches
/// a default rule's names and addresses as one category: a matcher that has
/// both takes two rules.
fn conjunction(matcher: &Matcher, sets: &mut RuleSets) -> Vec<Map<String, Value>> {
    let mut rule = Map::new();
    names(&mut rule, &matcher.name, sets);
    let mut addresses = Map::new();
    ips(&mut addresses, &matcher.ip, &matcher.geoip, sets);
    ports(&mut rule, "port", &matcher.port);
    strings(&mut rule, "source_ip_cidr", &matcher.source_ip);
    ports(&mut rule, "source_port", &matcher.source_port);
    if let Some(network) = matcher.network {
        rule.insert("network".to_owned(), Value::from(network_name(network)));
    }
    strings(&mut rule, "process_name", &matcher.process);
    if matcher.name.is_empty() {
        rule.extend(addresses);
        vec![rule]
    } else if addresses.is_empty() {
        vec![rule]
    } else {
        vec![rule, addresses]
    }
}

/// Inverted default rules all of which match where nothing in `unless` does:
/// one for the destination, names and addresses alike, and one for each other
/// category.
fn exceptions(unless: &Matcher, sets: &mut RuleSets) -> Vec<Map<String, Value>> {
    let mut destination = Map::new();
    names(&mut destination, &unless.name, sets);
    ips(&mut destination, &unless.ip, &unless.geoip, sets);
    let mut port = Map::new();
    ports(&mut port, "port", &unless.port);
    let mut source = Map::new();
    strings(&mut source, "source_ip_cidr", &unless.source_ip);
    let mut source_port = Map::new();
    ports(&mut source_port, "source_port", &unless.source_port);
    let network = unless.network.map(|network| {
        let mut map = Map::new();
        map.insert("network".to_owned(), Value::from(network_name(network)));
        map
    });
    let mut process = Map::new();
    strings(&mut process, "process_name", &unless.process);
    [destination, port, source, source_port]
        .into_iter()
        .chain(network)
        .chain([process])
        .filter(|map| !map.is_empty())
        .map(|mut map| {
            map.insert("invert".to_owned(), Value::Bool(true));
            map
        })
        .collect()
}

const fn network_name(network: Network) -> &'static str {
    match network {
        Network::Tcp => "tcp",
        Network::Udp => "udp",
    }
}

/// The names' fields of a rule, geosite as rule-sets.
fn names(map: &mut Map<String, Value>, names: &Names, sets: &mut RuleSets) {
    strings(map, "domain", &names.domain);
    strings(map, "domain_suffix", &names.domain_suffix);
    strings(map, "domain_keyword", &names.domain_keyword);
    strings(map, "domain_regex", &names.domain_regex);
    let tags: Vec<String> = names
        .geosite
        .iter()
        .map(|code| sets.tag(List::Geosite, code))
        .collect();
    strings(map, "rule_set", &tags);
}

/// The addresses' fields of a rule, geoip as rule-sets.
fn ips(map: &mut Map<String, Value>, ip: &[String], geoip: &[String], sets: &mut RuleSets) {
    strings(map, "ip_cidr", ip);
    let tags: Vec<String> = geoip
        .iter()
        .map(|code| sets.tag(List::Geoip, code))
        .collect();
    if !tags.is_empty() {
        let set = map
            .entry("rule_set")
            .or_insert_with(|| Value::from(Vec::<Value>::new()));
        if let Some(set) = set.as_array_mut() {
            set.extend(tags.into_iter().map(Value::from));
        }
    }
}

/// `key` set to `values` unless there are none.
fn strings(map: &mut Map<String, Value>, key: &str, values: &[String]) {
    if !values.is_empty() {
        map.insert(key.to_owned(), Value::from(values.to_vec()));
    }
}

/// Ports as `key`, single ones, and ranges as `key_range`, `first:last`.
fn ports(map: &mut Map<String, Value>, key: &str, ports: &[Ports]) {
    let (single, ranges): (Vec<&Ports>, Vec<&Ports>) =
        ports.iter().partition(|ports| ports.first == ports.last);
    if !single.is_empty() {
        map.insert(
            key.to_owned(),
            Value::from(single.iter().map(|ports| ports.first).collect::<Vec<_>>()),
        );
    }
    if !ranges.is_empty() {
        map.insert(
            format!("{key}_range"),
            Value::from(
                ranges
                    .iter()
                    .map(|ports| format!("{}:{}", ports.first, ports.last))
                    .collect::<Vec<_>>(),
            ),
        );
    }
}

fn dns(model: &Model, sets: &mut RuleSets) -> Value {
    let dns = &model.dns;
    let bootstrap = match model.general.bootstrap_resolver {
        Some(resolver) => json!({
            "type": "udp",
            "tag": BOOTSTRAP,
            "server": resolver.ip().to_string(),
            "server_port": resolver.port(),
        }),
        // The router's own resolver, as honk's default is.
        None => json!({ "type": "local", "tag": BOOTSTRAP }),
    };
    let servers: Vec<Value> = dns.servers.iter().map(server).chain([bootstrap]).collect();
    let rules: Vec<Value> = dns
        .rules
        .iter()
        .map(|rule| {
            let mut map = Map::new();
            names(&mut map, &rule.name, sets);
            if !rule.types.is_empty() {
                let types: Vec<String> = rule
                    .types
                    .iter()
                    .map(|kind| kind.to_ascii_uppercase())
                    .collect();
                map.insert("query_type".to_owned(), Value::from(types));
            }
            match &rule.to {
                DnsTarget::Server(server) => {
                    map.insert("action".to_owned(), Value::from("route"));
                    map.insert("server".to_owned(), Value::from(server.as_str()));
                }
                // REFUSED, always: sing-box would drop queries instead once
                // it has refused 50 in 30 s, and clients ask for HTTPS
                // records with every name.
                DnsTarget::Reject => {
                    map.insert("action".to_owned(), Value::from("reject"));
                    map.insert("no_drop".to_owned(), Value::Bool(true));
                }
            }
            Value::Object(map)
        })
        .collect();
    let mut map = Map::new();
    map.insert("servers".to_owned(), Value::from(servers));
    if !rules.is_empty() {
        map.insert("rules".to_owned(), Value::from(rules));
    }
    map.insert("final".to_owned(), Value::from(dns.last.as_str()));
    match dns.prefer {
        Some(IpVersion::V4) => {
            map.insert("strategy".to_owned(), Value::from("prefer_ipv4"));
        }
        Some(IpVersion::V6) => {
            map.insert("strategy".to_owned(), Value::from("prefer_ipv6"));
        }
        None => {}
    }
    Value::Object(map)
}

/// A DNS server of the model as sing-box's typed one. UDP that falls back to
/// TCP is sing-box's `udp`, which asks again over TCP for an answer too long.
fn server(server: &Server) -> Value {
    let address = &server.address;
    let kind = match address.scheme {
        DnsScheme::Udp | DnsScheme::TcpUdp => "udp",
        DnsScheme::Tcp => "tcp",
        DnsScheme::Tls => "tls",
        DnsScheme::Https => "https",
        DnsScheme::H3 => "h3",
        DnsScheme::Quic => "quic",
    };
    let mut map = Map::new();
    map.insert("type".to_owned(), Value::from(kind));
    map.insert("tag".to_owned(), Value::from(server.name.as_str()));
    map.insert("server".to_owned(), Value::from(address.host.as_str()));
    if let Some(port) = address.port {
        map.insert("server_port".to_owned(), Value::from(port));
    }
    if let Some(path) = &address.path {
        map.insert("path".to_owned(), Value::from(path.as_str()));
    }
    if let Some(name) = &address.tls_server_name {
        map.insert(
            "tls".to_owned(),
            json!({ "enabled": true, "server_name": name }),
        );
    }
    detour(&mut map, &server.via);
    Value::Object(map)
}

/// A kind of list of meta-rules-dat. Closed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum List {
    Geosite,
    Geoip,
}

/// The rule-sets the rules name, each once, in the order first named.
#[derive(Debug, Default)]
struct RuleSets {
    lists: Vec<(List, String)>,
}

impl List {
    const fn as_str(self) -> &'static str {
        match self {
            Self::Geosite => "geosite",
            Self::Geoip => "geoip",
        }
    }
}

impl RuleSets {
    /// The tag of the rule-set of the `list` of `code`, noted.
    fn tag(&mut self, list: List, code: &str) -> String {
        if !self
            .lists
            .iter()
            .any(|(known, known_code)| *known == list && known_code == code)
        {
            self.lists.push((list, code.to_owned()));
        }
        format!("{}-{code}", list.as_str())
    }

    /// Whether any rule-set is fetched.
    fn remote(&self) -> bool {
        self.lists
            .iter()
            .any(|(list, code)| !(*list == List::Geoip && code == "private"))
    }

    /// The rule-sets' definitions.
    fn into_values(self) -> Vec<Value> {
        self.lists
            .into_iter()
            .map(|(list, code)| {
                let tag = format!("{}-{code}", list.as_str());
                if list == List::Geoip && code == "private" {
                    json!({ "type": "local", "tag": tag, "format": "source", "path": PRIVATE })
                } else {
                    json!({
                        "type": "remote",
                        "tag": tag,
                        "format": "binary",
                        "url": format!("{GEODATA}/{}/{code}.srs", list.as_str()),
                        "http_client": GEODATA_CLIENT,
                    })
                }
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;

    use super::*;
    use crate::{model, nodes};

    fn rendered(text: &str, cached: &[(&str, Vec<String>)]) -> (Value, Vec<LeftOut>) {
        let model = model::parse(&[(PathBuf::from("test.toml"), text.to_owned())]).unwrap();
        let nodes = nodes::assemble(&model, cached);
        let rendering = render(&model, &nodes);
        (
            serde_json::from_str(&rendering.text).unwrap(),
            rendering.left_out,
        )
    }

    const DNS: &str = r#"
        [[dns.server]]
        name = "isp"
        address = "udp://203.0.113.53:53"
    "#;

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
