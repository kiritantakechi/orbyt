//! DNS: its servers, honk's upstreams, and the rules that choose among them.

use super::{
    route::{names, routed},
    section::{Section, call, quoted},
};
use crate::model::{Dns, DnsRule, DnsTarget, IpVersion};

/// The section of the model's `dns`.
pub(super) fn section(dns: &Dns) -> Section {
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing;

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
            section(&testing::model(model).dns).unindented(),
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
}
