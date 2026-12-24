//! DNS: its servers, and the rules that choose among them.

use std::net::IpAddr;

use serde_json::json;

use super::{object::Object, route::destination, rule_set::RuleSets};
use crate::{
    model::{Dns, DnsRule, DnsScheme, DnsTarget, General, Server},
    word::Word,
};

/// The DNS server that resolves the outbounds' hosts, and the other servers'.
pub(super) const BOOTSTRAP: &str = "bootstrap";

/// The model's `dns`, its lists noted in `sets`.
pub(super) fn object(dns: &Dns, general: &General, sets: &mut RuleSets) -> Object {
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
/// What has no detour goes direct, to a host that sing-box resolves itself: it
/// refuses `direct` as a detour, and a name that nothing is said to resolve.
fn server(server: &Server) -> Object {
    let address = &server.address;
    let kind = if address.scheme == DnsScheme::TcpUdp {
        DnsScheme::Udp
    } else {
        address.scheme
    };
    let is_resolved_here = server.via.group().is_none() && address.host.parse::<IpAddr>().is_err();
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
        .with("domain_resolver", is_resolved_here.then_some(BOOTSTRAP))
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

#[cfg(test)]
mod tests {
    use serde_json::Value;

    use super::*;
    use crate::testing;

    #[test]
    fn dns_servers_are_typed() {
        let model = r#"
            [general]
            bootstrap_resolver = "223.5.5.5"

            [[group]]
            name = "proxy"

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

            [[dns.server]]
            name = "named"
            address = "https://dns.example/dns-query"

            [[dns.server]]
            name = "far"
            address = "tls://dns.example"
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
        let model = testing::model(model);
        let dns = object(&model.dns, &model.general, &mut RuleSets::default());
        assert_eq!(
            Value::from(dns),
            json!({
                "servers": [
                    { "type": "udp", "tag": "local", "server": "223.5.5.5" },
                    {
                        "type": "https", "tag": "abroad", "server": "1.1.1.1",
                        "path": "/dns-query", "detour": "proxy",
                        "tls": { "enabled": true, "server_name": "cloudflare-dns.com" },
                    },
                    { "type": "tls", "tag": "quad9", "server": "2620:fe::fe", "server_port": 853 },
                    {
                        "type": "https", "tag": "named", "server": "dns.example",
                        "path": "/dns-query", "domain_resolver": "bootstrap",
                    },
                    { "type": "tls", "tag": "far", "server": "dns.example", "detour": "proxy" },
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
    }
}
