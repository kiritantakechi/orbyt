//! A node's outbound for sing-box, built from its share link (sing-box-backend
//! D6). A link that asks for something sing-box cannot do is left out, with
//! the reason, rather than dialed differently.

mod quic;
mod shadowsocks;
mod stream;
mod v2ray;

use serde_json::Value;

use super::object::Object;
use crate::uri::Uri;

/// Why sing-box cannot dial a link.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(super) enum Unsupported {
    /// The scheme is none sing-box dials.
    #[error("sing-box does not dial {0}://")]
    Scheme(String),
    /// The link needs something sing-box does not have.
    #[error("sing-box has no {0}")]
    Feature(String),
    /// The link lacks a part, or has one that cannot be read.
    #[error("the link has {0}")]
    Malformed(&'static str),
}

/// sing-box's outbound `tag` for the node of `link`.
///
/// # Errors
///
/// When sing-box cannot dial the link as it is written.
pub(super) fn outbound(tag: &str, link: &str) -> Result<Value, Unsupported> {
    let uri = Uri::parse(link).ok_or(Unsupported::Malformed("no scheme"))?;
    let outbound = match uri.scheme() {
        "ss" => shadowsocks::outbound(&uri)?,
        "vmess" => v2ray::vmess(&uri)?,
        "vless" => v2ray::vless(&uri)?,
        "trojan" => v2ray::trojan(&uri)?,
        "hysteria2" | "hy2" => quic::hysteria2(&uri)?,
        "hysteria" => quic::hysteria(&uri)?,
        "tuic" => quic::tuic(&uri)?,
        "anytls" => v2ray::anytls(&uri)?,
        "socks" | "socks5" | "socks4" | "socks4a" => socks(&uri)?,
        other => return Err(Unsupported::Scheme(other.to_owned())),
    };
    Ok(outbound.with("tag", tag).into())
}

/// Something sing-box does not have.
fn lacking<T>(feature: impl Into<String>) -> Result<T, Unsupported> {
    Err(Unsupported::Feature(feature.into()))
}

/// `value`, when there is one: one of `known`, or else a `feature` sing-box
/// does not have.
fn one_of<'a>(
    feature: &str,
    known: &[&str],
    value: Option<&'a str>,
) -> Result<Option<&'a str>, Unsupported> {
    match value {
        Some(value) if !known.contains(&value) => lacking(format!("{feature} {value}")),
        value => Ok(value),
    }
}

/// An outbound of `kind`, to `host`.
fn to(kind: &str, host: &str) -> Result<Object, Unsupported> {
    if host.is_empty() {
        return Err(Unsupported::Malformed("no server"));
    }
    Ok(Object::of(kind).with("server", host))
}

/// An outbound of `kind`, to the link's server and port.
fn server(kind: &str, uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let port = uri.port().ok_or(Unsupported::Malformed("no port"))?;
    Ok(to(kind, uri.host())?.with("server_port", port))
}

/// The link's user information, decoded, which the protocol needs.
fn credential(uri: &Uri<'_>) -> Result<String, Unsupported> {
    uri.user().ok_or(Unsupported::Malformed("no credential"))
}

/// A comma-separated list, its items trimmed.
fn list(text: &str) -> Vec<String> {
    text.split(',')
        .map(str::trim)
        .filter(|item| !item.is_empty())
        .map(str::to_owned)
        .collect()
}

/// SOCKS, of the version its scheme names, 5 unless it does.
fn socks(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let version = match uri.scheme() {
        "socks4" => "4",
        "socks4a" => "4a",
        _ => "5",
    };
    let (name, password) = match uri.user_pair() {
        Some((name, password)) => (Some(name), Some(password)),
        None => (uri.user(), None),
    };
    Ok(server("socks", uri)?
        .with("version", version)
        .with("username", name)
        .with("password", password))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    /// The outbound `n` of `link`.
    pub(super) fn rendered(link: &str) -> Value {
        outbound("n", link).unwrap()
    }

    /// Why sing-box does not dial `link`.
    pub(super) fn refused(link: &str) -> String {
        outbound("n", link).unwrap_err().to_string()
    }

    #[test]
    fn anytls_and_socks() {
        assert_eq!(
            rendered("anytls://pw@a.example:443?sni=s.example&fp=chrome"),
            json!({
                "type": "anytls", "tag": "n", "server": "a.example", "server_port": 443,
                "password": "pw",
                "tls": {
                    "enabled": true, "server_name": "s.example",
                    "utls": { "enabled": true, "fingerprint": "chrome" },
                },
            })
        );
        assert_eq!(
            rendered("socks5://198.51.100.53:1080"),
            json!({
                "type": "socks", "tag": "n", "server": "198.51.100.53", "server_port": 1080,
                "version": "5",
            })
        );
        // base64(user:pw)
        let socks = rendered("socks://dXNlcjpwdw==@s.example:1080");
        assert_eq!(socks.get("username").unwrap(), "user");
        assert_eq!(socks.get("password").unwrap(), "pw");
        assert_eq!(
            rendered("socks4a://s.example:1080").get("version").unwrap(),
            "4a"
        );
    }

    #[test]
    fn other_schemes_are_left_out() {
        assert_eq!(
            refused("juicity://u:p@j.example:443"),
            "sing-box does not dial juicity://"
        );
        assert_eq!(refused("ssr://x"), "sing-box does not dial ssr://");
    }
}
