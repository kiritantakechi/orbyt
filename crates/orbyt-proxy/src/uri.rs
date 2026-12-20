//! A share link's parts, as a backend that builds its own configuration from
//! the link reads them: `scheme://userinfo@host:port/path?query#fragment`.

/// A share link, split into its parts. The parts are as written but for the
/// scheme, lowercased, the host, without an IPv6 address's brackets, and the
/// query's names and values, decoded.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Uri<'a> {
    scheme: String,
    user: Option<&'a str>,
    host: &'a str,
    port: Option<&'a str>,
    path: &'a str,
    query: Vec<(String, String)>,
}

impl<'a> Uri<'a> {
    /// `text` split into its parts; `None` when it has no `scheme://`.
    pub(crate) fn parse(text: &'a str) -> Option<Self> {
        let (scheme, rest) = text.split_once("://")?;
        let rest = rest.split_once('#').map_or(rest, |(before, _)| before);
        let (rest, query) = rest.split_once('?').unwrap_or((rest, ""));
        // The user information may hold a `/`, as Shadowsocks' base64 does:
        // the path starts after the host.
        let (user, rest) = rest
            .rsplit_once('@')
            .map_or((None, rest), |(user, rest)| (Some(user), rest));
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
        let query = query
            .split('&')
            .filter(|pair| !pair.is_empty())
            .map(|pair| {
                let (name, value) = pair.split_once('=').unwrap_or((pair, ""));
                (percent_decode(name), percent_decode(value))
            })
            .collect();
        Some(Self {
            scheme: scheme.to_ascii_lowercase(),
            user,
            host,
            port,
            path,
            query,
        })
    }

    /// The scheme, lowercased.
    pub(crate) fn scheme(&self) -> &str {
        &self.scheme
    }

    /// The user information before `@`, decoded; `None` when there is none.
    pub(crate) fn user(&self) -> Option<String> {
        self.user.map(percent_decode)
    }

    /// The user information as written.
    pub(crate) const fn raw_user(&self) -> Option<&'a str> {
        self.user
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
        self.port.and_then(|port| port.parse().ok())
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

    /// The query's names and values, decoded, in order.
    pub(crate) fn pairs(&self) -> impl Iterator<Item = (&str, &str)> {
        self.query
            .iter()
            .map(|(name, value)| (name.as_str(), value.as_str()))
    }

    /// Whether the query's `name` says yes: `1` or `true`.
    pub(crate) fn flag(&self, name: &str) -> bool {
        self.query(name)
            .is_some_and(|value| value == "1" || value.eq_ignore_ascii_case("true"))
    }
}

/// `text` with its `%XX` escapes decoded; invalid UTF-8 is replaced.
pub(crate) fn percent_decode(text: &str) -> String {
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

    #[test]
    fn parts_are_split() {
        let uri = Uri::parse(
            "VLESS://id%40x@hk.example:443/p/q?type=ws&path=%2Fws%3Fed%3D2048&flag#HK 01",
        )
        .unwrap();
        assert_eq!(uri.scheme(), "vless");
        assert_eq!(uri.user().as_deref(), Some("id@x"));
        assert_eq!(uri.raw_user(), Some("id%40x"));
        assert_eq!(uri.host(), "hk.example");
        assert_eq!(uri.port(), Some(443));
        assert_eq!(uri.path(), "/p/q");
        assert_eq!(uri.query("type"), Some("ws"));
        assert_eq!(uri.query("path"), Some("/ws?ed=2048"));
        assert_eq!(uri.query("flag"), None);
        assert_eq!(uri.query("fragment"), None);
        let slashed = Uri::parse("ss://YWVz/LTEy+OA==@s.example:8388/?plugin=x").unwrap();
        assert_eq!(slashed.raw_user(), Some("YWVz/LTEy+OA=="));
        assert_eq!(slashed.host(), "s.example");
        assert_eq!(slashed.path(), "/");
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
        assert_eq!(percent_decode("%zz+"), "%zz+");
    }
}
