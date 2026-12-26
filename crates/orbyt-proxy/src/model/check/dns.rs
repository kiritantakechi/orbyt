//! DNS: its servers, its rules, and the server of what none matches.

use std::collections::HashSet;

use super::{
    group::read_way,
    matcher,
    read::{each, invalid, kept, placed, read, read_all, read_names, read_word, required},
};
use crate::model::{
    Dns, DnsAddress, DnsRule, DnsTarget, ModelError, Names, Server,
    files::Files,
    raw::{RawDns, RawDnsRule, RawServer},
};

/// The query types a DNS rule may name.
const QUERY_TYPES: [&str; 12] = [
    "a", "aaaa", "any", "cname", "https", "mx", "ns", "ptr", "soa", "srv", "svcb", "txt",
];

/// The model's `dns`; its servers may go through the `groups`.
pub(super) fn check(
    raw: RawDns,
    files: Files<'_>,
    groups: &HashSet<String>,
) -> Result<Dns, ModelError> {
    let RawDns {
        prefer,
        last,
        server,
        rule,
    } = raw;
    let server = server.into_inner();
    let names = read_names("dns.server", server.iter().map(|raw| &raw.name))?;
    let first = server
        .first()
        .map(|server| server.name.clone())
        .ok_or_else(|| invalid("dns", "no server; add a [[dns.server]]"))?;
    Ok(Dns {
        prefer: prefer
            .map(|text| read_word("dns.prefer", &text))
            .transpose()?,
        servers: each(server, |server| check_server(server, groups))?,
        rules: placed(files, "dns.rule", rule, |place, rule| {
            check_rule(place, rule, &names)
        })?,
        last: last.map_or(Ok(first), |last| read_server("dns.final", &last, &names))?,
    })
}

fn check_server(raw: RawServer, groups: &HashSet<String>) -> Result<Server, ModelError> {
    let RawServer { name, address, via } = raw;
    let place = |key: &str| format!("dns.server {name:?}: {key}");
    let address = required(&place("address"), address)?;
    Ok(Server {
        address: DnsAddress::parse(&address)
            .map_err(|error| invalid(&place("address"), format_args!("{address:?}: {error}")))?,
        via: read_way(&place("via"), via.as_deref(), groups)?,
        name,
    })
}

/// `text` as one of the DNS servers, by name.
fn read_server(place: &str, text: &str, servers: &HashSet<String>) -> Result<String, ModelError> {
    read(
        place,
        "DNS server",
        text,
        kept(|text| servers.contains(text)),
    )
}

fn check_rule(
    place: &str,
    raw: RawDnsRule,
    servers: &HashSet<String>,
) -> Result<DnsRule, ModelError> {
    let RawDnsRule {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
        types,
        to,
    } = raw;
    let name = Names {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
    };
    let name = matcher::check_names(place, name)?;
    let types = read_all(
        &format!("{place}: type"),
        &format!("query type a rule may name: {}", QUERY_TYPES.join(", ")),
        types,
        |text| kept(|text| QUERY_TYPES.contains(&text))(&text.to_ascii_lowercase()),
    )?;
    if name.is_empty() && types.is_empty() {
        return Err(invalid(place, "matches nothing; dns.final takes the rest"));
    }
    let to = match to.as_str() {
        "reject" => DnsTarget::Reject,
        server => DnsTarget::Server(read_server(&format!("{place}: to"), server, servers)?),
    };
    Ok(DnsRule { name, types, to })
}

#[cfg(test)]
mod tests {
    use crate::testing::assert_refused;

    #[test]
    fn settings_are_checked() {
        assert_refused(&[
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"udp://8.8.8.8\"\nvia = \"block\"\n",
                "dns.server \"x\": via: block lets nothing through",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"8.8.8.8\"\n",
                "dns.server \"x\": address: \"8.8.8.8\": one of udp",
            ),
            ("[dns]\nprefer = \"ipv5\"\n", "dns.prefer"),
        ]);
    }

    #[test]
    fn rules_are_checked() {
        assert_refused(&[
            ("[[dns.rule]]\nto = \"isp\"\n", "matches nothing"),
            (
                "[[dns.rule]]\ntype = [\"bogus\"]\nto = \"isp\"\n",
                "no query type",
            ),
        ]);
    }
}
