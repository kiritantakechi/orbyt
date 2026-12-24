//! A share link's parts: `scheme://userinfo@host:port/path?query#fragment`.

use orbyt_daemon::Base64;

use crate::text;

/// The settings that say whether the server's certificate goes unchecked.
pub(crate) const INSECURE: [&str; 3] = ["allowInsecure", "allow_insecure", "insecure"];

/// A share link, split into its parts. The parts are as written but for the
/// scheme, lowercased, the host, without an IPv6 address's brackets, the
/// query's names and values and the fragment, decoded.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Uri<'a> {
    scheme: String,
    /// All between `://` and the query or the fragment.
    body: &'a str,
    user: Option<&'a str>,
    host: &'a str,
    port: Option<&'a str>,
    path: &'a str,
    /// The query as written.
    settings: &'a str,
    query: Vec<(String, String)>,
    fragment: Option<String>,
}

impl<'a> Uri<'a> {
    /// `text` split into its parts; `None` when it has no `scheme://`.
    pub(crate) fn parse(text: &'a str) -> Option<Self> {
        let (scheme, rest) = text.split_once("://")?;
        let (rest, fragment) = rest
            .split_once('#')
            .map_or((rest, None), |(rest, fragment)| (rest, Some(fragment)));
        let (body, settings) = rest.split_once('?').unwrap_or((rest, ""));
        // The user information may hold a `/`, as Shadowsocks' base64 does:
        // the path starts after the host.
        let (user, rest) = body
            .rsplit_once('@')
            .map_or((None, body), |(user, rest)| (Some(user), rest));
        let (server, path) = rest
            .find('/')
            .map_or((rest, ""), |slash| rest.split_at(slash));
        let (host, port) = match server.strip_prefix('[') {
            Some(bracketed) => {
                let (host, after) = bracketed.split_once(']')?;
                (host, after.strip_prefix(':'))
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

    /// The scheme, lowercased.
    pub(crate) fn scheme(&self) -> &str {
        &self.scheme
    }

    /// The body: all between `://` and the query.
    pub(crate) const fn body(&self) -> &'a str {
        self.body
    }

    /// The body of a link that is base64 as a whole, decoded; `None` when it
    /// is not.
    pub(crate) fn encoded_body(&self) -> Option<String> {
        Base64::decode_text(self.body)
    }

    /// The user information before `@`, decoded; `None` when there is none.
    pub(crate) fn user(&self) -> Option<String> {
        self.user
            .filter(|user| !user.is_empty())
            .map(percent_decode)
    }

    /// The two parts a `:` divides the user information into, which some
    /// links write in base64; `None` when it has no `:`.
    pub(crate) fn user_pair(&self) -> Option<(String, String)> {
        self.user
            .and_then(Base64::decode_text)
            .as_deref()
            .and_then(pair)
            .or_else(|| self.user().as_deref().and_then(pair))
    }

    /// The host: a name, or an address without brackets.
    pub(crate) const fn host(&self) -> &'a str {
        self.host
    }

    /// The port as written: a number, or for a link that hops, a list.
    pub(crate) const fn port_text(&self) -> Option<&'a str> {
        self.port
    }

    /// The port, when it is one number.
    pub(crate) fn port(&self) -> Option<u16> {
        self.port.and_then(text::parse_port)
    }

    /// The path, from its `/`, as written.
    pub(crate) const fn path(&self) -> &'a str {
        self.path
    }

    /// The first value of the query's `name`, decoded; `None` when it is
    /// not there or empty.
    pub(crate) fn query(&self, name: &str) -> Option<&str> {
        self.query
            .iter()
            .find(|(key, _)| key == name)
            .map(|(_, value)| value.as_str())
            .filter(|value| !value.is_empty())
    }

    /// The query's settings, `name=value`, as written, in order.
    pub(crate) fn settings(&self) -> impl Iterator<Item = &'a str> {
        self.settings.split('&')
    }

    /// The query's names and values, decoded, in order.
    pub(crate) fn pairs(&self) -> impl Iterator<Item = (&str, &str)> {
        self.query
            .iter()
            .map(|(name, value)| (name.as_str(), value.as_str()))
    }

    /// Whether the link leaves the server's certificate unchecked.
    pub(crate) fn is_insecure(&self) -> bool {
        INSECURE.iter().any(|name| self.flag(name))
    }

    /// Whether the query's `name` says yes: `1` or `true`.
    pub(crate) fn flag(&self, name: &str) -> bool {
        self.query(name)
            .is_some_and(|value| value == "1" || value.eq_ignore_ascii_case("true"))
    }

    /// The fragment, decoded; `None` when there is none.
    pub(crate) fn fragment(&self) -> Option<&str> {
        self.fragment.as_deref()
    }
}

/// What is before the first `:` of `text`, and what is after it.
pub(crate) fn pair(text: &str) -> Option<(String, String)> {
    text.split_once(':')
        .map(|(first, second)| (first.to_owned(), second.to_owned()))
}

/// `text` with its `%XX` escapes decoded; invalid UTF-8 is replaced.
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

/// `text` with every byte escaped as `%XX` but those that mean themselves
/// anywhere in a URI: letters, digits and `-._~`.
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

/// The value of a hexadecimal digit.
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
        assert_eq!(uri.query("fragment"), None);
        assert_eq!(uri.fragment(), Some("HK 01"));
        let slashed = Uri::parse("ss://YWVz/LTEy+OA==@s.example:8388/?plugin=x").unwrap();
        assert_eq!(slashed.user().as_deref(), Some("YWVz/LTEy+OA=="));
        assert_eq!(slashed.host(), "s.example");
        assert_eq!(slashed.path(), "/");
    }

    #[test]
    fn pairs_are_plain_or_in_base64() {
        let user_pair = |link: &str| Uri::parse(link).unwrap().user_pair();
        let pair = Some(("user".to_owned(), "p:w".to_owned()));
        assert_eq!(user_pair("socks5://user:p%3Aw@s.example:1"), pair);
        // base64(user:p:w)
        assert_eq!(user_pair("socks5://dXNlcjpwOnc=@s.example:1"), pair);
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
        let plain = Uri::parse("trojan://pw@a.example:443").unwrap();
        assert_eq!(plain.encoded_body(), None);
    }

    #[test]
    fn ipv6_hosts_lose_their_brackets() {
        let uri = Uri::parse("trojan://pw@[2001:db8::1]:8443?sni=a.example").unwrap();
        assert_eq!(uri.host(), "2001:db8::1");
        assert_eq!(uri.port(), Some(8443));
        let bare = Uri::parse("socks5://[2001:db8::2]").unwrap();
        assert_eq!(bare.host(), "2001:db8::2");
        assert_eq!(bare.port(), None);
    }

    #[test]
    fn hopping_ports_are_kept_as_written() {
        let uri = Uri::parse("hysteria2://pw@h.example:443,20000-30000/?sni=x").unwrap();
        assert_eq!(uri.port_text(), Some("443,20000-30000"));
        assert_eq!(uri.port(), None);
        assert_eq!(uri.path(), "/");
    }

    #[test]
    fn flags_say_yes_two_ways() {
        let uri = Uri::parse("tuic://u:p@h.example:1?a=1&b=TRUE&c=0").unwrap();
        assert!(uri.flag("a"));
        assert!(uri.flag("b"));
        assert!(!uri.flag("c"));
        assert!(!uri.flag("d"));
    }

    #[test]
    fn escapes_are_decoded() {
        assert_eq!(percent_decode("%E9%A6%99%E6%B8%AF%2001"), "香港 01");
        assert_eq!(percent_decode("100%"), "100%");
        assert_eq!(percent_decode("%zz%+5"), "%zz%+5");
        assert_eq!(percent_encode("p:w@香-1"), "p%3Aw%40%E9%A6%99-1");
    }
}
