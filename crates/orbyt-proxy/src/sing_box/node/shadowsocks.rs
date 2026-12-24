//! Shadowsocks, and the plugins sing-box has for it.

use super::to;
use crate::{
    nodes::{Unsupported, lacking, one_of},
    shadowsocks::Shadowsocks,
    sing_box::object::Object,
    text,
    uri::Uri,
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

/// Shadowsocks, with the plugin a link names.
pub(super) fn outbound(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let Shadowsocks {
        method,
        password,
        host,
        port,
    } = Shadowsocks::of(uri)?;
    one_of("Shadowsocks cipher", &CIPHERS, Some(&method))?;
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
    let options = plugin
        .zip(options)
        .map(|(plugin, options)| plugin_options(plugin, options))
        .transpose()?;
    Ok(to("shadowsocks", &host)?
        .with("server_port", port)
        .with("method", method)
        .with("password", password)
        .with("plugin", plugin)
        .with("plugin_opts", options.filter(|options| !options.is_empty())))
}

/// The options that `text` gives `plugin`, `name=value` or a name alone, all
/// of them ones sing-box can read.
fn plugin_options(plugin: &str, text: &str) -> Result<String, Unsupported> {
    let malformed = Unsupported::Malformed("plugin options that cannot be read");
    let options: Vec<(&str, &str)> = text
        .split(';')
        .filter(|option| !option.is_empty())
        .map(|option| option.split_once('=').unwrap_or((option, "1")))
        .collect();
    let modes: &[&str] = if options.iter().any(|(name, _)| *name == "tls") {
        &["websocket", "quic"]
    } else {
        &["websocket"]
    };
    for &(name, value) in &options {
        match (plugin, name) {
            ("obfs-local", "obfs") => {
                one_of("obfs", &["http", "tls"], Some(value))?;
            }
            ("v2ray-plugin", "mode") => {
                one_of("v2ray-plugin mode", modes, Some(value))?;
            }
            ("v2ray-plugin", "mux") if value.parse::<u16>().is_err() => return Err(malformed),
            ("v2ray-plugin", "path") if !text::has_whole_escapes(value) => return Err(malformed),
            ("v2ray-plugin", "cert" | "certRaw") => return lacking("v2ray-plugin certificate"),
            _ if name.is_empty() || name.contains('\\') || value.contains('\\') => {
                return Err(malformed);
            }
            _ => {}
        }
    }
    Ok(options
        .iter()
        .map(|(name, value)| format!("{name}={value}"))
        .collect::<Vec<_>>()
        .join(";"))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::super::tests::rendered;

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
            rendered("ss://2022-blake3-aes-128-gcm:AAAAAAAAAAAAAAAAAAAA%2Bw%3D%3D@[2001:db8::1]:1")
                .get("password")
                .unwrap(),
            "AAAAAAAAAAAAAAAAAAAA+w=="
        );
        // Legacy: base64(aes-128-gcm:pw@ss.example:8388).
        assert_eq!(
            rendered("ss://YWVzLTEyOC1nY206cHdAc3MuZXhhbXBsZTo4Mzg4#n"),
            json!({
                "type": "shadowsocks", "tag": "n", "server": "ss.example", "server_port": 8388,
                "method": "aes-128-gcm", "password": "pw",
            })
        );
    }
}
