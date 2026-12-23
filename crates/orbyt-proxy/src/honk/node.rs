//! The nodes honk dials, and their links as it takes them.

use super::section::{Section, quoted};
use crate::nodes::Node;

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

/// Why honk cannot dial a link.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(super) enum Unsupported {
    /// The scheme is none honk dials.
    #[error("honk does not dial {0}://")]
    Scheme(String),
    /// The link has a `->` in it.
    #[error("honk reads a link no further than a ->")]
    Arrow,
}

/// The section of the nodes `dialed`, each by its name with its link.
pub(super) fn section(dialed: &[(&Node, String)]) -> Section {
    Section::new("node").with_lines(
        dialed
            .iter()
            .map(|(node, link)| format!("{}: {}", quoted(&node.name), quoted(link))),
    )
}

/// The link as honk takes it, `hy2://` as `hysteria2://`, which it is.
///
/// # Errors
///
/// When honk cannot take it: honk does not dial its scheme, or it has a
/// `->`, past which honk would read nothing.
pub(super) fn dialable(link: &str) -> Result<String, Unsupported> {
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn links_are_taken_as_honk_writes_their_scheme() {
        for (link, taken) in [
            ("ss://x@a.example:1#n", "ss://x@a.example:1#n"),
            ("HY2://x@a.example:1", "hysteria2://x@a.example:1"),
        ] {
            assert_eq!(dialable(link).as_deref(), Ok(taken));
        }
    }

    #[test]
    fn links_honk_cannot_read_are_left_out() {
        for (link, reason) in [
            ("ssr://x", "honk does not dial ssr://"),
            (
                "ss://x@a.example:1#a->b",
                "honk reads a link no further than a ->",
            ),
        ] {
            assert_eq!(dialable(link).unwrap_err().to_string(), reason);
        }
    }
}
