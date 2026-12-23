//! Shadowsocks links, SIP002's and the legacy form.

use super::{Unsupported, one_of, server};
use crate::{
    sing_box::object::Object,
    uri::{self, Uri},
};

/// The Shadowsocks ciphers sing-box has.
const CIPHERS: [&str; 18] = [
    "none",
    "aes-128-gcm",
    "aes-192-gcm",
    "aes-256-gcm",
    "chacha20-ietf-poly1305",
    "xchacha20-ietf-poly1305",
    "2022-blake3-aes-128-gcm",
    "2022-blake3-aes-256-gcm",
    "2022-blake3-chacha20-poly1305",
    "aes-128-ctr",
    "aes-192-ctr",
    "aes-256-ctr",
    "aes-128-cfb",
    "aes-192-cfb",
    "aes-256-cfb",
    "rc4-md5",
    "chacha20-ietf",
    "xchacha20",
];

/// Shadowsocks: SIP002, its user information in base64 or not, or the legacy
/// form, `method:password@host:port` in base64 as a whole.
pub(super) fn outbound(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let (user, outbound) = if uri.user().is_some() {
        (uri.user_pair(), server("shadowsocks", uri)?)
    } else {
        let body = uri
            .encoded_body()
            .ok_or(Unsupported::Malformed("no SIP002 or legacy form"))?;
        let (user, address) = body
            .rsplit_once('@')
            .ok_or(Unsupported::Malformed("no server"))?;
        let address = format!("ss://{address}");
        let address = Uri::parse(&address).ok_or(Unsupported::Malformed("no server"))?;
        (uri::pair(user), server("shadowsocks", &address)?)
    };
    let (method, password) = user.ok_or(Unsupported::Malformed("no method:password"))?;
    let method = method.to_ascii_lowercase();
    let method = one_of("Shadowsocks cipher", &CIPHERS, Some(&method))?;
    let (plugin, options) = uri
        .query("plugin")
        .map(|plugin| plugin.split_once(';').unwrap_or((plugin, "")))
        .unzip();
    let plugin = match plugin {
        Some("simple-obfs") => Some("obfs-local"),
        plugin => one_of(
            "Shadowsocks plugin",
            &["obfs-local", "v2ray-plugin"],
            plugin,
        )?,
    };
    Ok(outbound
        .with("method", method)
        .with("password", password)
        .with("plugin", plugin)
        .with("plugin_opts", options.filter(|options| !options.is_empty())))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::super::tests::{refused, rendered};

    #[test]
    fn shadowsocks_takes_every_form() {
        // SIP002, base64url user information, with obfs.
        assert_eq!(
            rendered(
                "ss://YWVzLTI1Ni1nY206cHc@s.example:8388/?plugin=obfs-local%3Bobfs%3Dhttp%3Bobfs-host%3Dh.example#n"
            ),
            json!({
                "type": "shadowsocks", "tag": "n", "server": "s.example", "server_port": 8388,
                "method": "aes-256-gcm", "password": "pw",
                "plugin": "obfs-local", "plugin_opts": "obfs=http;obfs-host=h.example",
            })
        );
        // SIP002 with a 2022 cipher, percent-encoded.
        assert_eq!(
            rendered("ss://2022-blake3-aes-128-gcm:a%2Bb%3D@[2001:db8::1]:1")
                .get("password")
                .unwrap(),
            "a+b="
        );
        // Legacy: base64(aes-128-gcm:pw@ss.example:8388).
        assert_eq!(
            rendered("ss://YWVzLTEyOC1nY206cHdAc3MuZXhhbXBsZTo4Mzg4#n"),
            json!({
                "type": "shadowsocks", "tag": "n", "server": "ss.example", "server_port": 8388,
                "method": "aes-128-gcm", "password": "pw",
            })
        );
        assert_eq!(
            refused("ss://YWVzOnB3@s.example:1"),
            "sing-box has no Shadowsocks cipher aes"
        );
        assert_eq!(
            refused("ss://YWVzLTI1Ni1nY206cHc@s.example:1?plugin=kcptun"),
            "sing-box has no Shadowsocks plugin kcptun"
        );
    }
}
