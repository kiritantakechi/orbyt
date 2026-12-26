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
        length.is_none_or(|text| {
            // As a number is written: `/08` and `/+8` are none to sing-box.
            text.parse::<u8>()
                .is_ok_and(|length| length <= most && length.to_string() == text)
        })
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
            let pattern = read(&place, what, &pattern, kept(text::is_quotable))?;
            let what = "expression the backends read alike: it has a flag x, u or R, a class \
                        within a class, or && -- or ~~ in one";
            read(&place, what, &pattern, kept(is_shared_expression))
        })?,
        geosite: read_codes(&at("geosite"), geosite)?,
    })
}

/// Whether `pattern`, an expression without backslashes, is one to sing-box as
/// it is to honk. honk's are those of Rust's regex, sing-box's those of RE2,
/// without the flags `x`, `u` and `R`, a class within a class, and what
/// intersects or subtracts classes.
fn is_shared_expression(pattern: &str) -> bool {
    let has_own_flag = pattern.split("(?").skip(1).any(|group| {
        group
            .chars()
            .take_while(|character| character.is_ascii_alphabetic() || *character == '-')
            .any(|flag| "xuR".contains(flag))
    });
    let mut rest = pattern;
    while let Some((_, class)) = rest.split_once('[') {
        // A `]` first in a class is one of its characters.
        let class = class.strip_prefix('^').unwrap_or(class);
        let class = class.strip_prefix(']').unwrap_or(class);
        let (class, after) = class.split_once(']').unwrap_or((class, ""));
        if ["[", "&&", "--", "~~"]
            .iter()
            .any(|own| class.contains(own))
        {
            return false;
        }
        rest = after;
    }
    !has_own_flag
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
    use super::is_shared_expression;
    use crate::testing::assert_refused;

    #[test]
    fn expressions_are_what_both_backends_read() {
        for pattern in [
            "^ad[0-9]+[.]example$",
            "(?i)^a&&b$",
            "(?P<u>x)(?:R)",
            "[]a-z][^]&]",
        ] {
            assert!(is_shared_expression(pattern), "{pattern}");
        }
        for pattern in [
            "(?x) a b",
            "(?i-u:a)",
            "[a-z&&[^b]]",
            "[a-z--b]",
            "x[a[bc]]",
        ] {
            assert!(!is_shared_expression(pattern), "{pattern}");
        }
    }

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
                "[[route.rule]]\ndomain_regex = [\"(?x) a\"]\nto = \"direct\"\n",
                "read alike",
            ),
            (
                "[[route.rule]]\nip = [\"10.0.0.0/33\"]\nto = \"direct\"\n",
                "no address or network",
            ),
            (
                "[[route.rule]]\nip = [\"10.0.0.0/08\"]\nto = \"direct\"\n",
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
                "0.toml:1: route.rule: unless: ip",
            ),
        ]);
    }
}
