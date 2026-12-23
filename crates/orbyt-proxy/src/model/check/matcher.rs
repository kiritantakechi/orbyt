//! What a rule matches: names, which DNS rules match too, addresses, ports and
//! programs.

use std::net::IpAddr;

use super::read::{each, kept, read, read_all, read_expression, read_word};
use crate::{
    model::{
        Matcher, ModelError, Names, Ports,
        raw::{RawMatcher, RawPorts},
    },
    text,
};

/// What the rule at `place` matches, every condition of it.
pub(super) fn check(place: &str, raw: RawMatcher) -> Result<Matcher, ModelError> {
    let RawMatcher {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
        ip,
        geoip,
        port,
        source_ip,
        source_port,
        network,
        process,
    } = raw;
    let name = Names {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
    };
    let at = |key: &str| format!("{place}: {key}");
    let addresses = |key: &str, texts: Vec<String>| {
        read_all(&at(key), "address or network", texts, kept(is_network))
    };
    let ports = |key: &str, ports: Vec<RawPorts>| {
        let texts = ports.iter().map(ToString::to_string).collect();
        read_all(&at(key), "port or range of them", texts, Ports::parse)
    };
    let is_program = |text: &str| text::is_made_of(text, "._+-");
    Ok(Matcher {
        name: check_names(place, name)?,
        ip: addresses("ip", ip)?,
        geoip: read_codes(&at("geoip"), geoip)?,
        port: ports("port", port)?,
        source_ip: addresses("source_ip", source_ip)?,
        source_port: ports("source_port", source_port)?,
        network: network
            .map(|text| read_word(&at("network"), &text))
            .transpose()?,
        process: read_all(&at("process"), "program's name", process, kept(is_program))?,
    })
}

/// Whether `text` is an address or a network, such as `203.0.113.1` or
/// `2001:db8::/32`.
fn is_network(text: &str) -> bool {
    let (address, length) = text
        .split_once('/')
        .map_or((text, None), |(address, length)| (address, Some(length)));
    address.parse::<IpAddr>().is_ok_and(|address| {
        let most = if address.is_ipv4() { 32 } else { 128 };
        length.is_none_or(|length| length.parse::<u8>().is_ok_and(|length| length <= most))
    })
}

/// The names a rule matches: domain names, in lower case, and geosite's lists.
pub(super) fn check_names(place: &str, raw: Names) -> Result<Names, ModelError> {
    let Names {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
    } = raw;
    let at = |key: &str| format!("{place}: {key}");
    let domains = |key: &str, texts: Vec<String>| {
        read_all(&at(key), "domain name", texts, |text| {
            kept(|text| text::is_made_of(text, "._-"))(&text.to_ascii_lowercase())
        })
    };
    // A suffix is written with its dot or without.
    let suffixes = domain_suffix
        .iter()
        .map(|suffix| suffix.trim_start_matches('.').to_owned())
        .collect();
    Ok(Names {
        domain: domains("domain", domain)?,
        domain_suffix: domains("domain_suffix", suffixes)?,
        domain_keyword: domains("domain_keyword", domain_keyword)?,
        domain_regex: each(domain_regex, |pattern| {
            let place = at("domain_regex");
            let what = "expression without quotes, backslashes and control characters; [.] is a \
                        literal dot";
            read_expression(&place, &pattern)?;
            read(&place, what, &pattern, kept(text::is_quotable))
        })?,
        geosite: read_codes(&at("geosite"), geosite)?,
    })
}

/// Codes of geosite and geoip lists, such as `cn`, `google@cn` or
/// `geolocation-!cn`.
fn read_codes(place: &str, texts: Vec<String>) -> Result<Vec<String>, ModelError> {
    read_all(place, "list's code", texts, |text| {
        kept(|text| text::is_made_of(text, "!@._-"))(&text.to_ascii_lowercase())
    })
}

#[cfg(test)]
mod tests {
    use crate::testing::assert_refused;

    #[test]
    fn values_are_checked() {
        assert_refused(&[
            (
                "[[route.rule]]\ndomain = [\"a b\"]\nto = \"direct\"\n",
                "no domain name",
            ),
            (
                "[[route.rule]]\ndomain_regex = [\"(\"]\nto = \"direct\"\n",
                "domain_regex",
            ),
            (
                "[[route.rule]]\ndomain_regex = [\"it's\"]\nto = \"direct\"\n",
                "without quotes",
            ),
            (
                "[[route.rule]]\nip = [\"10.0.0.0/33\"]\nto = \"direct\"\n",
                "no address or network",
            ),
            (
                "[[route.rule]]\nport = [\"9-1\"]\nto = \"direct\"\n",
                "port: \"9-1\" is no port",
            ),
            (
                "[[route.rule]]\nnetwork = \"sctp\"\nto = \"direct\"\n",
                "none of tcp, udp",
            ),
            (
                "[[route.rule]]\nprocess = [\"a b\"]\nto = \"direct\"\n",
                "no program's name",
            ),
            (
                "[[route.rule]]\ngeosite = [\"c n\"]\nto = \"direct\"\n",
                "no list's code",
            ),
            (
                "[[route.rule]]\nport = [1]\nunless = { ip = [\"x\"] }\nto = \"direct\"\n",
                "route.rule 1: unless: ip",
            ),
        ]);
    }
}
