//! Share links, as far as the engine reads them: the scheme, which says
//! whether a backend dials the node, and the name the link gives itself.
//! The rest of a link is the backend's to read.

use crate::base64;

/// A share link: `scheme://…` on one line, without the quote and backslash
/// a backend's quoted strings stop at or escape with.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Link<'a> {
    text: &'a str,
    scheme: &'a str,
    rest: &'a str,
}

impl<'a> Link<'a> {
    /// `text`, trimmed, as a share link; `None` when it is none.
    pub(crate) fn parse(text: &'a str) -> Option<Self> {
        let text = text.trim();
        let (scheme, rest) = text.split_once("://")?;
        let well_formed = scheme.starts_with(|character: char| character.is_ascii_alphabetic())
            && scheme
                .chars()
                .all(|character| character.is_ascii_alphanumeric() || "+-.".contains(character))
            && !text
                .chars()
                .any(|character| character.is_control() || character == '\'' || character == '\\');
        well_formed.then_some(Self { text, scheme, rest })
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
    /// honk names a node (honk's nodes reference). Empty when none of these
    /// is there.
    pub(crate) fn name(&self) -> String {
        let (before_fragment, fragment) = self
            .rest
            .split_once('#')
            .map_or((self.rest, None), |(before, fragment)| {
                (before, Some(fragment))
            });
        let remark = before_fragment.split_once('?').and_then(|(_, query)| {
            query.split('&').find_map(|pair| {
                pair.strip_prefix("remarks=")
                    .or_else(|| pair.strip_prefix("remark="))
            })
        });
        let named = fragment
            .or(remark)
            .map(percent_decode)
            .filter(|name| !name.trim().is_empty())
            .or_else(|| self.vmess().and_then(|payload| payload.name));
        named.unwrap_or_else(|| {
            self.host()
                .map(|host| format!("{}-{host}", self.scheme))
                .unwrap_or_default()
        })
    }

    /// The server's host, as the authority or a payload names it.
    fn host(&self) -> Option<String> {
        if let Some(payload) = self.vmess() {
            return payload.host;
        }
        let authority = self
            .rest
            .split(['/', '?', '#'])
            .next()
            .filter(|authority| !authority.is_empty())?;
        let server = match authority.rsplit_once('@') {
            Some((_, server)) => server.to_owned(),
            // A legacy Shadowsocks link encodes method:password@host:port.
            None if self.scheme == "ss" => {
                let decoded = String::from_utf8(base64::decode(authority)?).ok()?;
                decoded.rsplit_once('@')?.1.to_owned()
            }
            None => authority.to_owned(),
        };
        let host = match server.strip_prefix('[') {
            Some(bracketed) => bracketed.split(']').next(),
            None => server.split(':').next(),
        };
        host.filter(|host| !host.is_empty()).map(str::to_owned)
    }

    /// A VMess link's JSON payload, when it has one.
    fn vmess(&self) -> Option<Vmess> {
        if self.scheme != "vmess" {
            return None;
        }
        let encoded = self.rest.split('#').next()?;
        let payload: serde_json::Value = serde_json::from_slice(&base64::decode(encoded)?).ok()?;
        let field = |key: &str| {
            payload
                .get(key)
                .and_then(serde_json::Value::as_str)
                .filter(|value| !value.trim().is_empty())
                .map(str::to_owned)
        };
        Some(Vmess {
            name: field("ps"),
            host: field("add"),
        })
    }
}

/// What the engine reads of a VMess payload.
#[derive(Debug)]
struct Vmess {
    name: Option<String>,
    host: Option<String>,
}

/// `text` with its `%XX` escapes decoded; invalid UTF-8 is replaced.
fn percent_decode(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut decoded = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while let Some(&byte) = bytes.get(index) {
        let escaped = (byte == b'%')
            .then(|| bytes.get(index + 1..index + 3))
            .flatten()
            .and_then(|hex| std::str::from_utf8(hex).ok())
            .and_then(|hex| u8::from_str_radix(hex, 16).ok());
        if let Some(value) = escaped {
            decoded.push(value);
            index += 3;
        } else {
            decoded.push(byte);
            index += 1;
        }
    }
    String::from_utf8_lossy(&decoded).into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn name(text: &str) -> String {
        Link::parse(text).unwrap().name()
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
    fn links_a_backend_cannot_quote_are_refused() {
        for text in [
            "not a link",
            "://host",
            "1ss://host",
            "ss://it's",
            "ss://a\\b",
            "ss://a\nb",
        ] {
            assert!(Link::parse(text).is_none(), "{text:?}");
        }
    }

    #[test]
    fn scheme_and_text_are_kept() {
        let link = Link::parse("  hysteria2://pw@h.example:443#x \n").unwrap();
        assert_eq!(link.scheme(), "hysteria2");
        assert_eq!(link.as_str(), "hysteria2://pw@h.example:443#x");
    }
}
