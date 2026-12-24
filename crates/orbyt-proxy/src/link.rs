//! Share links, as far as the engine reads them: the scheme, which says
//! whether a backend dials the node, and the name the link gives itself.
//! The rest of a link is the backend's to read.

use crate::{uri::Uri, vmess::Payload};

/// The schemes of share links: the ones a backend dials, and others that
/// clients share, whose nodes are named among those left out. Any other
/// scheme's is an address, not a node.
const SCHEMES: [&str; 20] = [
    "ss",
    "ssr",
    "vmess",
    "vless",
    "trojan",
    "trojan-go",
    "anytls",
    "hysteria2",
    "hy2",
    "hysteria",
    "tuic",
    "juicity",
    "socks",
    "socks5",
    "socks4",
    "socks4a",
    "wireguard",
    "wg",
    "naive+https",
    "snell",
];

/// A share link: `scheme://…` on one line, of a scheme that links have,
/// without the quote and backslash a backend's quoted strings stop at or
/// escape with.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Link<'a> {
    text: &'a str,
    scheme: &'a str,
}

impl<'a> Link<'a> {
    /// `text`, trimmed, as a share link; `None` when it is none.
    pub(crate) fn parse(text: &'a str) -> Option<Self> {
        let text = text.trim();
        let (scheme, _) = text.split_once("://")?;
        let is_link = SCHEMES
            .iter()
            .any(|known| known.eq_ignore_ascii_case(scheme))
            && !text.contains(|character: char| {
                character.is_control() || character == '\'' || character == '\\'
            });
        is_link.then_some(Self { text, scheme })
    }

    /// The whole link.
    pub(crate) const fn as_str(&self) -> &'a str {
        self.text
    }

    /// The scheme, as written.
    pub(crate) const fn scheme(&self) -> &'a str {
        self.scheme
    }

    /// The name the link gives itself: its fragment, else its `remarks` or
    /// `remark` query, else a VMess payload's `ps`, else `scheme-host`, as
    /// honk names a node (honk's nodes reference). `None` when none of these
    /// is there.
    pub(crate) fn name(&self) -> Option<String> {
        let uri = Uri::parse(self.text)?;
        let payload = Payload::of(&uri);
        uri.fragment()
            .filter(|name| !name.trim().is_empty())
            .or_else(|| uri.query("remarks"))
            .or_else(|| uri.query("remark"))
            .map(str::to_owned)
            .or_else(|| payload.as_ref()?.field("ps"))
            .or_else(|| {
                let host = match &payload {
                    Some(payload) => payload.field("add")?,
                    None => host(&uri)?,
                };
                Some(format!("{}-{host}", self.scheme))
            })
    }
}

/// The server's host, which a legacy Shadowsocks link has in base64, with
/// the rest of `method:password@host:port`.
fn host(uri: &Uri<'_>) -> Option<String> {
    let legacy = (uri.scheme() == "ss" && uri.user().is_none())
        .then(|| uri.encoded_body())
        .flatten()
        .map(|body| format!("ss://{body}"));
    let host = match &legacy {
        Some(plain) => Uri::parse(plain)?.host().to_owned(),
        None => uri.host().to_owned(),
    };
    Some(host).filter(|host| !host.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn name(text: &str) -> String {
        Link::parse(text).unwrap().name().unwrap()
    }

    #[test]
    fn fragment_names_the_node() {
        assert_eq!(
            name("vless://id@hk.example:443?security=reality#HK-DC-01"),
            "HK-DC-01"
        );
        assert_eq!(
            name("trojan://pw@example.net:443#%E9%A6%99%E6%B8%AF%2001"),
            "香港 01"
        );
    }

    #[test]
    fn remark_names_a_node_without_a_fragment() {
        assert_eq!(
            name("vless://id@h.example:443?type=ws&remarks=JP%2002"),
            "JP 02"
        );
    }

    #[test]
    fn vmess_payload_names_the_node() {
        // {"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x"}
        let link = "vmess://eyJ2IjoiMiIsInBzIjoiVVMgMDEiLCJhZGQiOiJ1cy5leGFtcGxlIiwicG9ydCI6IjQ0MyIsImlkIjoieCJ9";
        assert_eq!(name(link), "US 01");
    }

    #[test]
    fn unnamed_link_is_named_by_scheme_and_host() {
        assert_eq!(name("socks5://198.51.100.53:1080"), "socks5-198.51.100.53");
        assert_eq!(name("trojan://pw@[2001:db8::1]:443"), "trojan-2001:db8::1");
        // ss://base64(aes-128-gcm:pw@ss.example:8388)
        assert_eq!(
            name("ss://YWVzLTEyOC1nY206cHdAc3MuZXhhbXBsZTo4Mzg4"),
            "ss-ss.example"
        );
    }

    #[test]
    fn addresses_and_links_a_backend_cannot_quote_are_refused() {
        for text in [
            "not a link",
            "://host",
            "https://example.com/renew",
            "ss://it's",
            "ss://a\\b",
            "ss://a\nb",
        ] {
            assert!(Link::parse(text).is_none(), "{text:?}");
        }
    }

    #[test]
    fn scheme_and_text_are_kept() {
        let link = Link::parse("  Hysteria2://pw@h.example:443#x \n").unwrap();
        assert_eq!(link.scheme(), "Hysteria2");
        assert_eq!(link.as_str(), "Hysteria2://pw@h.example:443#x");
    }
}
