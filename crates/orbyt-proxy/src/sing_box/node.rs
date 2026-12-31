//! Share-link translation into `sing-box` outbound objects.
//!
//! Any link requesting a protocol, transport, or option `sing-box` lacks or
//! would reject at startup is omitted with an explicit reason rather than
//! silently downgraded.

mod quic;
mod shadowsocks;
mod stream;
mod v2ray;

use super::object::Object;
use crate::{
    nodes::{Unsupported, lacking},
    text,
    uri::Uri,
};

/// sing-box's outbound for the node of `link`, without a tag.
///
/// # Errors
///
/// When sing-box cannot dial the link as it is written.
pub(super) fn outbound(link: &str) -> Result<Object, Unsupported> {
    let uri = Uri::parse(link).ok_or(Unsupported::Malformed("no scheme"))?;
    let outbound = match uri.scheme() {
        "ss" => shadowsocks::outbound(&uri),
        "vmess" => v2ray::vmess(&uri),
        "vless" => v2ray::vless(&uri),
        "trojan" => v2ray::trojan(&uri),
        "hysteria2" | "hy2" => quic::hysteria2(&uri),
        "hysteria" => quic::hysteria(&uri),
        "tuic" => quic::tuic(&uri),
        "anytls" => v2ray::anytls(&uri),
        "socks" | "socks5" | "socks4" | "socks4a" => socks(&uri),
        other => lacking(format!("{other}:// links")),
    }?;
    check_tls(&uri)?;
    Ok(outbound)
}

/// Fails when a link asks of TLS what sing-box does not take from one: to know
/// the server's certificate by its hash, or ECH.
fn check_tls(uri: &Uri<'_>) -> Result<(), Unsupported> {
    if uri.query("pinSHA256").is_some() {
        return lacking("certificate pinning by the certificate's hash");
    }
    if uri
        .query("ech")
        .is_some_and(|ech| text::parse_flag(ech) != Some(false))
    {
        return lacking("ECH from a share link");
    }
    Ok(())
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
    use serde_json::{Value, json};

    use super::*;

    /// The ID of the tests' users.
    pub(super) const ID: &str = "00000000-0000-4000-8000-000000000001";

    /// The outbound of `link`.
    pub(super) fn rendered(link: &str) -> Value {
        outbound(link).unwrap().into()
    }

    #[test]
    fn anytls_and_socks() {
        assert_eq!(
            rendered("anytls://pw@a.example:443?sni=s.example&fp=chrome"),
            json!({
                "type": "anytls", "server": "a.example", "server_port": 443,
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
                "type": "socks", "server": "198.51.100.53", "server_port": 1080,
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
}
