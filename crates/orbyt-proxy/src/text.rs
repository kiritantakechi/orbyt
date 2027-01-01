//! The forms a value's text takes: names, hosts, list codes, and what goes
//! between a backend's quotes.

use std::net::{Ipv4Addr, Ipv6Addr};

use orbyt_daemon::Base64;

/// Names the backends keep for themselves, and the model's own `own` and
/// `bootstrap` (sing-box's DNS server of `general.bootstrap_resolver`): no
/// group, subscription or DNS server takes one, in any case.
pub(crate) const RESERVED: [&str; 9] = [
    "direct",
    "block",
    "reject",
    "own",
    "bootstrap",
    "final",
    "fallback",
    "default",
    "must",
];
/// The shortest API token: 128 bits as hexadecimal is 32 characters, and the
/// backends warn below 16.
pub(crate) const SHORTEST_SECRET: usize = 16;
/// The longest host name, and the longest label of one.
const LONGEST_HOST: usize = 253;
const LONGEST_LABEL: usize = 63;

/// Whether `text` may name a group, a subscription or a DNS server: a
/// letter, then letters, digits, `-` and `_`, at most 64 of them, and none
/// of the reserved names.
pub(crate) fn is_name(text: &str) -> bool {
    text.len() <= 64
        && text.starts_with(|character: char| character.is_ascii_alphabetic())
        && is_made_of(text, "-_")
        && !RESERVED
            .iter()
            .any(|reserved| reserved.eq_ignore_ascii_case(text))
}

/// Whether `text` is one or more ASCII letters, digits and characters of
/// `others`.
pub(crate) fn is_made_of(text: &str, others: &str) -> bool {
    !text.is_empty()
        && text
            .chars()
            .all(|character| character.is_ascii_alphanumeric() || others.contains(character))
}

/// Whether `character` ends or escapes a quoted string of a backend's, or
/// breaks its line.
pub(crate) fn breaks_quotes(character: char) -> bool {
    breaks_links(character) || character == '"'
}

/// Whether `character` does so to a link, which honk alone has, in single
/// quotes.
pub(crate) fn breaks_links(character: char) -> bool {
    character.is_control() || "'\\".contains(character)
}

/// Whether `character` ends a group's name in honk's configuration, which has
/// the name without quotes and in lists.
pub(crate) fn breaks_group_names(character: char) -> bool {
    "#{},|".contains(character)
}

/// Whether `text` goes between a backend's quotes as it is, and is not
/// blank.
pub(crate) fn is_quotable(text: &str) -> bool {
    !text.trim().is_empty() && !text.contains(breaks_quotes)
}

/// Whether `text` is printable ASCII, and not empty: a header's value.
pub(crate) fn is_printable(text: &str) -> bool {
    !text.is_empty() && text.bytes().all(|byte| (b' '..=b'~').contains(&byte))
}

/// Whether `text` is an API token both backends take.
pub(crate) fn is_secret(text: &str) -> bool {
    text.len() >= SHORTEST_SECRET
        && text.bytes().all(|byte| byte.is_ascii_graphic())
        && is_quotable(text)
}

/// Whether `text` is a host name: dot-separated labels of letters, digits,
/// `-` and `_`.
pub(crate) fn is_host_name(text: &str) -> bool {
    text.len() <= LONGEST_HOST
        && text
            .split('.')
            .all(|label| label.len() <= LONGEST_LABEL && is_made_of(label, "-_"))
}

/// Whether `text` is a Host as a browser sends one, and as honk takes one in
/// `allowed_hosts`: a name whose labels have inner hyphens alone, an IPv4
/// address or an IPv6 address in brackets, and then a port or none.
pub(crate) fn is_authority(text: &str) -> bool {
    let (host, port) = split_port(text);
    let is_host = match unbracketed(host) {
        Some(address) => address.parse::<Ipv6Addr>().is_ok(),
        None => {
            host.parse::<Ipv4Addr>().is_ok()
                || (is_host_name(host)
                    && host.split('.').all(|label| {
                        !label.contains('_') && !label.starts_with('-') && !label.ends_with('-')
                    }))
        }
    };
    is_host && port.is_none_or(|port| parse_port(port).is_some())
}

/// The host of a Host as an HTTP request has one: without its port, and an
/// IPv6 address without its brackets.
pub(crate) fn host_of(authority: &str) -> &str {
    let (host, _) = split_port(authority);
    unbracketed(host).unwrap_or(host)
}

/// `authority` at the `:` before its port, if it has one: an IPv6 address
/// without brackets has none.
fn split_port(authority: &str) -> (&str, Option<&str>) {
    match authority.rsplit_once(':') {
        Some((host, port)) if !host.contains(':') || host.ends_with(']') => (host, Some(port)),
        _ => (authority, None),
    }
}

fn unbracketed(host: &str) -> Option<&str> {
    host.strip_prefix('[')?.strip_suffix(']')
}

/// Whether every `%` of `text` starts an escape, `%XX`, without which a
/// backend takes `text` for no URL's path.
pub(crate) fn has_whole_escapes(text: &str) -> bool {
    text.split('%').skip(1).all(|after| {
        after
            .as_bytes()
            .get(..2)
            .is_some_and(|digits| digits.iter().all(u8::is_ascii_hexdigit))
    })
}

/// Whether `text` is a UUID: 32 hexadecimal digits, in one piece or in the
/// five that hyphens divide them into.
pub(crate) fn is_uuid(text: &str) -> bool {
    let pieces: Vec<usize> = text.split('-').map(str::len).collect();
    matches!(*pieces, [32] | [8, 4, 4, 4, 12])
        && text
            .bytes()
            .all(|byte| byte == b'-' || byte.is_ascii_hexdigit())
}

/// `text` as a key of `length` bytes, in base64.
pub(crate) fn parse_key(text: &str, length: usize) -> Option<Vec<u8>> {
    Base64::decode(text).filter(|key| key.len() == length)
}

/// `bytes` in base64 as a link has them: in the URL-safe alphabet, without
/// padding.
pub(crate) fn url_safe(bytes: &[u8]) -> String {
    let encoded = Base64::encode(bytes).replace('+', "-").replace('/', "_");
    encoded.trim_end_matches('=').to_owned()
}

/// `text` as a link's switch: `1` or `true` when it is on, `0` or `false`
/// when it is off.
pub(crate) fn parse_flag(text: &str) -> Option<bool> {
    match text {
        "1" => Some(true),
        "0" => Some(false),
        _ => text.to_ascii_lowercase().parse().ok(),
    }
}

/// `text` as a port: digits alone, and not 0.
pub(crate) fn parse_port(text: &str) -> Option<u16> {
    text.bytes()
        .all(|byte| byte.is_ascii_digit())
        .then(|| text.parse().ok())
        .flatten()
        .filter(|&port| port != 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_are_words_no_backend_keeps() {
        for name in ["proxy", "US-ISP_01", "a"] {
            assert!(is_name(name), "{name}");
        }
        let long = "a".repeat(65);
        for name in ["", "1a", "a b", "é", "direct", "Final", "bootstrap", &long] {
            assert!(!is_name(name), "{name}");
        }
    }

    #[test]
    fn escapes_are_two_digits() {
        for path in ["/", "/a%20b", "%E9%A6%99"] {
            assert!(has_whole_escapes(path), "{path}");
        }
        for path in ["%", "/%2", "/%zz", "/%+5", "/%é"] {
            assert!(!has_whole_escapes(path), "{path}");
        }
    }

    #[test]
    fn uuids_are_32_digits() {
        for uuid in [
            "00000000-0000-4000-8000-00000000000A",
            "0000000000004000800000000000000a",
        ] {
            assert!(is_uuid(uuid), "{uuid}");
        }
        for text in [
            "",
            "id",
            "00000000-0000-4000-8000-00000000000g",
            "0000000-00000-4000-8000-000000000001",
            "000000000000-4000-8000-0000000000001",
        ] {
            assert!(!is_uuid(text), "{text}");
        }
    }

    #[test]
    fn keys_are_read_in_any_base64_and_written_url_safe() {
        for text in ["+/8=", "-_8", "-_8="] {
            let key = parse_key(text, 2).unwrap();
            assert_eq!(url_safe(&key), "-_8", "{text}");
        }
        assert_eq!(parse_key("-_8", 3), None);
        assert_eq!(parse_key("key!", 3), None);
    }

    #[test]
    fn authorities_are_hosts_as_a_browser_sends_them() {
        for host in [
            "proxy.example",
            "proxy.example:8443",
            "localhost",
            "192.0.2.1",
            "192.0.2.1:9527",
            "[2001:db8::1]",
            "[2001:db8::1]:443",
        ] {
            assert!(is_authority(host), "{host}");
        }
        for host in [
            "",
            "https://proxy.example",
            "proxy.example/ui",
            "proxy_x.example",
            "-proxy.example",
            "proxy-.example",
            "proxy..example",
            "proxy.example:",
            "proxy.example:0",
            "proxy.example:+443",
            "proxy.example:65536",
            "2001:db8::1",
            "[2001:db8::1",
            "[proxy.example]",
        ] {
            assert!(!is_authority(host), "{host}");
        }
    }

    #[test]
    fn an_authority_s_host_is_bare() {
        for (authority, host) in [
            ("cdn.example", "cdn.example"),
            ("cdn.example:8443", "cdn.example"),
            ("[2001:db8::1]", "2001:db8::1"),
            ("[2001:db8::1]:443", "2001:db8::1"),
            ("2001:db8::1", "2001:db8::1"),
        ] {
            assert_eq!(host_of(authority), host, "{authority}");
        }
    }

    #[test]
    fn flags_are_digits_or_words() {
        for (text, flag) in [
            ("1", Some(true)),
            ("TRUE", Some(true)),
            ("0", Some(false)),
            ("false", Some(false)),
            ("", None),
            ("2", None),
            ("yes", None),
        ] {
            assert_eq!(parse_flag(text), flag, "{text:?}");
        }
    }
}
