//! Share-link URI parser: `scheme://userinfo@host:port/path?query#fragment`.

use orbyt_daemon::Base64;

use crate::text;

/// The names of a link's switch that leaves the server's certificate
/// unchecked.
pub(crate) const INSECURE: [&str; 3] = ["allowInsecure", "allow_insecure", "insecure"];

/// Decomposed share-link URI with lowercased scheme, unbracketed IPv6 host, and
/// percent-decoded query parameters and fragment.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Uri<'a> {
    scheme: String,
    /// Substring between `://` and `?query` or `#fragment`.
    body: &'a str,
    user: Option<&'a str>,
    host: &'a str,
    port: Option<&'a str>,
    path: &'a str,
    /// Raw query string as written.
    settings: &'a str,
    query: Vec<(String, String)>,
    fragment: Option<String>,
}

impl<'a> Uri<'a> {
    /// Splits `text` into URI components, returning `None` if `text` lacks
    /// `scheme://` or has malformed bracketed IPv6 authority syntax.
    pub(crate) fn parse(text: &'a str) -> Option<Self> {
        let (scheme, rest) = text.split_once("://")?;
        let (rest, fragment) = rest
            .split_once('#')
            .map_or((rest, None), |(rest, fragment)| (rest, Some(fragment)));
        let (body, settings) = rest.split_once('?').unwrap_or((rest, ""));
        // Base64 userinfo (e.g. Shadowsocks) may contain `/`, so locate `@`
        // before splitting the path after the server authority.
        let (user, rest) = body
            .rsplit_once('@')
            .map_or((None, body), |(user, rest)| (Some(user), rest));
        let (server, path) = rest
            .find('/')
            .map_or((rest, ""), |slash| rest.split_at(slash));
        let (host, port) = match server.strip_prefix('[') {
            Some(bracketed) => {
                let (host, after) = bracketed.split_once(']')?;
                let port = if after.is_empty() {
                    None
                } else {
                    Some(after.strip_prefix(':')?)
                };
                (host, port)
            }
            None => server
                .rsplit_once(':')
                .map_or((server, None), |(host, port)| (host, Some(port))),
        };
        let query = settings
            .split('&')
            .filter(|pair| !pair.is_empty())
            .map(|pair| {
                let (name, value) = pair.split_once('=').unwrap_or((pair, ""));
                (percent_decode(name), percent_decode(value))
            })
            .collect();
        Some(Self {
            scheme: scheme.to_ascii_lowercase(),
            body,
            user,
            host,
            port: port.filter(|port| !port.is_empty()),
            path,
            settings,
            query,
            fragment: fragment.map(percent_decode),
        })
    }

    /// Returns the lowercased URI scheme.
    pub(crate) fn scheme(&self) -> &str {
        &self.scheme
    }

    /// Returns the raw substring between `://` and `?query` / `#fragment`.
    pub(crate) const fn body(&self) -> &'a str {
        self.body
    }

    /// Decodes a whole-body Base64 payload (handling percent-escaped Base64 and
    /// optional trailing `/` before `?query`), returning `None` if `body` is not
    /// Base64-encoded UTF-8.
    pub(crate) fn encoded_body(&self) -> Option<String> {
        if let Some(plain) = Base64::decode_text(self.body) {
            return Some(plain);
        }
        let decoded = percent_decode(self.body);
        Base64::decode_text(&decoded)
            .or_else(|| decoded.strip_suffix('/').and_then(Base64::decode_text))
    }

    /// Returns percent-decoded userinfo before `@`, or `None` if absent/empty.
    pub(crate) fn user(&self) -> Option<String> {
        self.user
            .filter(|user| !user.is_empty())
            .map(percent_decode)
    }

    /// Splits userinfo on its first `:`, supporting both plain `id:secret` and
    /// (optionally percent-encoded) Base64 `base64(id:secret)`.
    pub(crate) fn user_pair(&self) -> Option<(String, String)> {
        let user = self.user()?;
        pair(&user).or_else(|| Base64::decode_text(&user).as_deref().and_then(pair))
    }

    /// Returns the host (domain name or unbracketed IP literal).
    pub(crate) const fn host(&self) -> &'a str {
        self.host
    }

    /// Returns the raw port text (single port or port-hopping range list).
    pub(crate) const fn port_text(&self) -> Option<&'a str> {
        self.port
    }

    /// Parses the port when it is a single non-zero 16-bit integer.
    pub(crate) fn port(&self) -> Option<u16> {
        self.port.and_then(text::parse_port)
    }

    /// Returns the raw path starting at `/`, or `""` when absent.
    pub(crate) const fn path(&self) -> &'a str {
        self.path
    }

    /// Returns the first non-empty percent-decoded query value for `name`.
    pub(crate) fn query(&self, name: &str) -> Option<&str> {
        self.pairs()
            .find(|&(key, value)| key == name && !value.is_empty())
            .map(|(_, value)| value)
    }

    /// Iterates over raw `&`-delimited query segments in wire order.
    pub(crate) fn settings(&self) -> impl Iterator<Item = &'a str> {
        self.settings.split('&')
    }

    /// Iterates over percent-decoded `(name, value)` query pairs in wire order.
    pub(crate) fn pairs(&self) -> impl Iterator<Item = (&str, &str)> {
        self.query
            .iter()
            .map(|(name, value)| (name.as_str(), value.as_str()))
    }

    /// Returns `true` if any certificate-skip query flag is enabled.
    pub(crate) fn is_insecure(&self) -> bool {
        INSECURE.iter().any(|name| self.flag(name))
    }

    /// Returns `true` when query parameter `name` is a switch that is on.
    pub(crate) fn flag(&self, name: &str) -> bool {
        self.query(name).and_then(text::parse_flag) == Some(true)
    }

    /// Returns the percent-decoded `#fragment`, if present.
    pub(crate) fn fragment(&self) -> Option<&str> {
        self.fragment.as_deref()
    }
}

/// Splits `text` at its first `:`.
pub(crate) fn pair(text: &str) -> Option<(String, String)> {
    text.split_once(':')
        .map(|(first, second)| (first.to_owned(), second.to_owned()))
}

/// Decodes `%XX` hex escapes in `text`, replacing invalid UTF-8 sequences with `U+FFFD`.
fn percent_decode(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut decoded = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while let Some(&byte) = bytes.get(index) {
        let escaped = match bytes.get(index..index + 3) {
            Some(&[b'%', high, low]) => digit(high).zip(digit(low)),
            _ => None,
        };
        if let Some((high, low)) = escaped {
            decoded.push((high << 4) | low);
            index += 3;
        } else {
            decoded.push(byte);
            index += 1;
        }
    }
    String::from_utf8_lossy(&decoded).into_owned()
}

/// Percent-encodes every byte outside RFC 3986 unreserved characters (`ALPHA / DIGIT / "-" / "." / "_" / "~"`).
pub(crate) fn percent_encode(text: &str) -> String {
    text.bytes()
        .map(|byte| {
            if byte.is_ascii_alphanumeric() || b"-._~".contains(&byte) {
                char::from(byte).to_string()
            } else {
                format!("%{byte:02X}")
            }
        })
        .collect()
}

fn digit(byte: u8) -> Option<u8> {
    char::from(byte)
        .to_digit(16)
        .and_then(|value| u8::try_from(value).ok())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parts_are_split() {
        let uri = Uri::parse(
            "VLESS://id%40x@hk.example:443/p/q?type=ws&path=%2Fws%3Fed%3D2048&flag#HK 01",
        )
        .unwrap();
        assert_eq!(uri.scheme(), "vless");
        assert_eq!(uri.user().as_deref(), Some("id@x"));
        assert_eq!(uri.host(), "hk.example");
        assert_eq!(uri.port(), Some(443));
        assert_eq!(uri.path(), "/p/q");
        assert_eq!(uri.query("type"), Some("ws"));
        assert_eq!(uri.query("path"), Some("/ws?ed=2048"));
        assert_eq!(uri.query("flag"), None);
        let twice = Uri::parse("vless://id@hk.example:443?sni=&sni=a.example&sni=b").unwrap();
        assert_eq!(twice.query("sni"), Some("a.example"));
        assert_eq!(uri.query("fragment"), None);
        assert_eq!(uri.fragment(), Some("HK 01"));
        let slashed = Uri::parse("ss://YWVz/LTEy+OA==@s.example:8388/?plugin=x").unwrap();
        assert_eq!(slashed.user().as_deref(), Some("YWVz/LTEy+OA=="));
        assert_eq!(slashed.host(), "s.example");
        assert_eq!(slashed.path(), "/");
    }

    #[test]
    fn pairs_are_plain_or_in_base64_including_percent_encoded_padding() {
        let user_pair = |link: &str| Uri::parse(link).unwrap().user_pair();
        let pair = Some(("user".to_owned(), "p:w".to_owned()));
        assert_eq!(user_pair("socks5://user:p%3Aw@s.example:1"), pair);
        // base64(user:p:w) = dXNlcjpwOnc= (raw and percent-encoded `=`)
        assert_eq!(user_pair("socks5://dXNlcjpwOnc=@s.example:1"), pair);
        assert_eq!(user_pair("socks5://dXNlcjpwOnc%3D@s.example:1"), pair);
        assert_eq!(user_pair("socks5://user@s.example:1"), None);
        assert_eq!(user_pair("socks5://s.example:1"), None);
    }

    #[test]
    fn bodies_may_be_base64_as_a_whole() {
        // base64(aes-128-gcm:pw@ss.example:8388)
        let uri =
            Uri::parse("ss://YWVzLTEyOC1nY206cHdAc3MuZXhhbXBsZTo4Mzg4?remark=x#SS 01").unwrap();
        assert_eq!(
            uri.encoded_body().as_deref(),
            Some("aes-128-gcm:pw@ss.example:8388")
        );
        // Percent-encoded padding and trailing `/` before query parameters.
        let escaped =
            Uri::parse("ss://YWVzLTI1Ni1nY206cHdAcy5leGFtcGxlOjgzODg%3D/?plugin=x").unwrap();
        assert_eq!(
            escaped.encoded_body().as_deref(),
            Some("aes-256-gcm:pw@s.example:8388")
        );
        let plain = Uri::parse("trojan://pw@a.example:443").unwrap();
        assert_eq!(plain.encoded_body(), None);
    }

    #[test]
    fn ipv6_hosts_lose_their_brackets_and_reject_trailing_garbage() {
        let uri = Uri::parse("trojan://pw@[2001:db8::1]:8443?sni=a.example").unwrap();
        assert_eq!(uri.host(), "2001:db8::1");
        assert_eq!(uri.port(), Some(8443));
        let bare = Uri::parse("socks5://[2001:db8::2]").unwrap();
        assert_eq!(bare.host(), "2001:db8::2");
        assert_eq!(bare.port(), None);
        assert_eq!(Uri::parse("socks5://[2001:db8::2]garbage"), None);
    }

    #[test]
    fn hopping_ports_are_kept_as_written() {
        let uri = Uri::parse("hysteria2://pw@h.example:443,20000-30000/?sni=x").unwrap();
        assert_eq!(uri.port_text(), Some("443,20000-30000"));
        assert_eq!(uri.port(), None);
        assert_eq!(uri.path(), "/");
    }

    #[test]
    fn a_flag_is_on_or_it_is_not_there() {
        let uri = Uri::parse("tuic://u:p@h.example:1?a=1&b=TRUE&c=0&d=on").unwrap();
        for (name, is_on) in [
            ("a", true),
            ("b", true),
            ("c", false),
            ("d", false),
            ("e", false),
        ] {
            assert_eq!(uri.flag(name), is_on, "{name}");
        }
    }

    #[test]
    fn escapes_are_decoded() {
        assert_eq!(percent_decode("%E9%A6%99%E6%B8%AF%2001"), "香港 01");
        assert_eq!(percent_decode("100%"), "100%");
        assert_eq!(percent_decode("%zz%+5"), "%zz%+5");
        assert_eq!(percent_encode("p:w@香-1"), "p%3Aw%40%E9%A6%99-1");
    }
}
