//! HTTP and HTTPS URL parser and relative-redirect resolver for subscription fetches.

use std::{fmt, net::Ipv6Addr};

use crate::{text, word::Word};

/// Validated `http` or `https` URL.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Url {
    pub(super) scheme: Scheme,
    pub(super) host: String,
    pub(super) port: u16,
    /// Request target (`path` and optional `?query`).
    pub(super) target: String,
}

/// Supported subscription transport schemes. Closed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Scheme {
    Http,
    Https,
}

/// URL validation failure.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(crate) enum UrlError {
    #[error("not an http or https URL")]
    Scheme,
    #[error("no host")]
    Host,
    #[error("a malformed port")]
    Port,
    #[error("a user and password in the URL; give them in its path or query")]
    Credentials,
    #[error("a blank, quote, backslash or control character; percent-encode it")]
    Character,
}

impl Url {
    /// Parses `text` as an `http` or `https` URL.
    ///
    /// # Errors
    ///
    /// Returns [`UrlError`] if `text` is not `http`/`https`, lacks a valid
    /// host, embeds userinfo credentials, has a malformed port or trailing
    /// authority characters, or contains unencoded whitespace/quotes/controls.
    pub(crate) fn parse(text: &str) -> Result<Self, UrlError> {
        if text.contains(char::is_whitespace) || text.contains(text::breaks_quotes) {
            return Err(UrlError::Character);
        }
        let (scheme, rest) = text.split_once("://").ok_or(UrlError::Scheme)?;
        let scheme = Scheme::from_word(&scheme.to_ascii_lowercase()).ok_or(UrlError::Scheme)?;
        let rest = rest.split('#').next().unwrap_or_default();
        let end = rest.find(['/', '?']).unwrap_or(rest.len());
        let (authority, target) = rest.split_at(end);
        if authority.contains('@') {
            return Err(UrlError::Credentials);
        }
        let (host, port) = match authority.strip_prefix('[') {
            Some(bracketed) => {
                let (host, after) = bracketed.split_once(']').ok_or(UrlError::Host)?;
                host.parse::<Ipv6Addr>().map_err(|_| UrlError::Host)?;
                let port = match after {
                    "" => None,
                    _ => Some(after.strip_prefix(':').ok_or(UrlError::Port)?),
                };
                (host, port)
            }
            None => authority
                .split_once(':')
                .map_or((authority, None), |(host, port)| (host, Some(port))),
        };
        if host.is_empty() {
            return Err(UrlError::Host);
        }
        let port = match port {
            Some(port) => text::parse_port(port).ok_or(UrlError::Port)?,
            None => scheme.port(),
        };
        let target = if target.starts_with('/') {
            target.to_owned()
        } else {
            format!("/{target}")
        };
        Ok(Self {
            scheme,
            host: host.to_ascii_lowercase(),
            port,
            target,
        })
    }

    /// Resolves an HTTP `Location` redirect target relative to `self`.
    pub(super) fn join(&self, location: &str) -> Result<Self, UrlError> {
        if is_absolute(location) {
            return Self::parse(location);
        }
        let scheme = self.scheme.as_str();
        if location.starts_with("//") {
            return Self::parse(&format!("{scheme}:{location}"));
        }
        let stripped = location.split('#').next().unwrap_or_default();
        if stripped.is_empty() {
            if location.contains(char::is_whitespace) || location.contains(text::breaks_quotes) {
                return Err(UrlError::Character);
            }
            return Ok(self.clone());
        }
        let path = self.target.split('?').next().unwrap_or_default();
        let base = if stripped.starts_with('/') {
            ""
        } else if stripped.starts_with('?') {
            path
        } else {
            path.rfind('/')
                .and_then(|slash| path.get(..=slash))
                .unwrap_or("/")
        };
        let authority = self.authority();
        Self::parse(&format!("{scheme}://{authority}{base}{location}"))
    }

    /// Formats the HTTP `Host` header (`host` or `[ipv6]`, appending `:port`
    /// only when non-default for the scheme).
    pub(super) fn authority(&self) -> String {
        let host = if self.host.contains(':') {
            format!("[{}]", self.host)
        } else {
            self.host.clone()
        };
        if self.port == self.scheme.port() {
            host
        } else {
            format!("{host}:{}", self.port)
        }
    }
}

/// Returns `true` when `location` begins with an RFC 3986 scheme (`ALPHA *( ALPHA / DIGIT / "+" / "-" / "." ) ":"`).
fn is_absolute(location: &str) -> bool {
    location.split_once(':').is_some_and(|(scheme, _)| {
        scheme.starts_with(|c: char| c.is_ascii_alphabetic()) && text::is_made_of(scheme, "+-.")
    })
}

/// Redacts the path and query (which frequently carry subscription tokens) when displayed.
impl fmt::Display for Url {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            formatter,
            "{}://{}/…",
            self.scheme.as_str(),
            self.authority()
        )
    }
}

impl Scheme {
    const fn port(self) -> u16 {
        match self {
            Self::Http => 80,
            Self::Https => 443,
        }
    }
}

impl Word for Scheme {
    const ALL: &'static [Self] = &[Self::Http, Self::Https];

    fn as_str(self) -> &'static str {
        match self {
            Self::Http => "http",
            Self::Https => "https",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn urls_parse() {
        let url = Url::parse("https://Sub.Example.net/api/v1/client/subscribe?token=abc").unwrap();
        assert_eq!(
            url,
            Url {
                scheme: Scheme::Https,
                host: "sub.example.net".to_owned(),
                port: 443,
                target: "/api/v1/client/subscribe?token=abc".to_owned(),
            }
        );
        let url = Url::parse("http://[2001:db8::50]:8080?x=1#y").unwrap();
        assert_eq!(
            (url.host.as_str(), url.port, url.target.as_str()),
            ("2001:db8::50", 8080, "/?x=1")
        );
        assert_eq!(url.authority(), "[2001:db8::50]:8080");
    }

    #[test]
    fn display_leaves_the_token_out() {
        let url = Url::parse("https://sub.example.net/s?token=secret").unwrap();
        assert_eq!(url.to_string(), "https://sub.example.net/…");
    }

    #[test]
    fn malformed_urls_are_refused() {
        let cases = [
            ("ftp://example.net/", UrlError::Scheme),
            ("example.net", UrlError::Scheme),
            ("https:///x", UrlError::Host),
            ("https://example.net:0/", UrlError::Port),
            ("https://example.net:99999/", UrlError::Port),
            ("https://example.net:+443/", UrlError::Port),
            ("https://[2001:db8::1]garbage/", UrlError::Port),
            ("https://[2001:db8::1]:0/", UrlError::Port),
            ("https://user:pw@example.net/", UrlError::Credentials),
            ("https://example.net/a b", UrlError::Character),
            ("https://[nope]/", UrlError::Host),
        ];
        for (text, error) in cases {
            assert_eq!(Url::parse(text), Err(error), "{text:?}");
        }
    }

    #[test]
    fn redirects_join() {
        let url = Url::parse("https://a.example/x/y?z").unwrap();
        assert_eq!(url.join("/b").unwrap().target, "/b");
        assert_eq!(url.join("c?d").unwrap().target, "/x/c?d");
        assert_eq!(url.join("?d").unwrap().target, "/x/y?d");
        assert_eq!(url.join("#frag").unwrap().target, "/x/y?z");
        assert_eq!(url.join("").unwrap().target, "/x/y?z");
        assert_eq!(url.join("//b.example/e").unwrap().host, "b.example");
        assert_eq!(
            url.join("http://c.example:81/").unwrap().authority(),
            "c.example:81"
        );
        let within = url.join("/b?url=https://d.example/e").unwrap();
        assert_eq!(
            (within.host.as_str(), within.target.as_str()),
            ("a.example", "/b?url=https://d.example/e")
        );
        assert_eq!(url.join("mailto:f"), Err(UrlError::Scheme));
    }
}
