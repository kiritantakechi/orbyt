//! A node's outbound for sing-box, built from its share link (sing-box-backend
//! D6). A link that asks for something sing-box cannot do is left out, with
//! the reason, rather than dialed differently.

use serde_json::{Value, json};

use super::object::Object;
use crate::{
    model::Ports,
    uri::{self, Uri},
    vmess::Payload,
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
/// The uTLS fingerprints sing-box has.
const FINGERPRINTS: [&str; 15] = [
    "chrome",
    "chrome_psk",
    "chrome_psk_shuffle",
    "chrome_padding_psk_shuffle",
    "chrome_pq",
    "chrome_pq_psk",
    "firefox",
    "edge",
    "safari",
    "360",
    "qq",
    "ios",
    "android",
    "random",
    "randomized",
];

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

/// A V2Ray-family link's transport and security, from a URI's query or a
/// VMess payload: the names are V2Ray's and Xray's.
#[derive(Debug, Default)]
struct Stream {
    network: Option<String>,
    header_type: Option<String>,
    host: Option<String>,
    path: Option<String>,
    service_name: Option<String>,
    early_data: Option<String>,
    security: Option<String>,
    sni: Option<String>,
    alpn: Option<String>,
    fingerprint: Option<String>,
    insecure: bool,
    public_key: Option<String>,
    short_id: Option<String>,
    ech: bool,
}

/// sing-box's outbound `tag` for the node of `link`.
///
/// # Errors
///
/// When sing-box cannot dial the link as it is written.
pub(super) fn outbound(tag: &str, link: &str) -> Result<Value, Unsupported> {
    let uri = Uri::parse(link).ok_or(Unsupported::Malformed("no scheme"))?;
    let outbound = match uri.scheme() {
        "ss" => shadowsocks(&uri)?,
        "vmess" => vmess(&uri)?,
        "vless" => vless(&uri)?,
        "trojan" => trojan(&uri)?,
        "hysteria2" | "hy2" => hysteria2(&uri)?,
        "hysteria" => hysteria(&uri)?,
        "tuic" => tuic(&uri)?,
        "anytls" => anytls(&uri)?,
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

/// Shadowsocks: SIP002, its user information in base64 or not, or the legacy
/// form, `method:password@host:port` in base64 as a whole.
fn shadowsocks(uri: &Uri<'_>) -> Result<Object, Unsupported> {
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

/// VMess: v2rayN's payload, or a URI as VLESS's.
fn vmess(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let Some(payload) = Payload::of(uri) else {
        let outbound = server("vmess", uri)?
            .with("uuid", credential(uri)?)
            .with("security", uri.query("encryption").unwrap_or("auto"));
        return Stream::of(uri).apply(outbound, "none");
    };
    let field = |key: &str| payload.field(key);
    let port = field("port")
        .and_then(|port| port.parse::<u16>().ok())
        .ok_or(Unsupported::Malformed("no port"))?;
    let uuid = field("id").ok_or(Unsupported::Malformed("no credential"))?;
    let alter_id = field("aid")
        .map(|aid| aid.parse::<u16>())
        .transpose()
        .map_err(|_| Unsupported::Malformed("an alterId that is no number"))?;
    let outbound = to("vmess", &field("add").unwrap_or_default())?
        .with("server_port", port)
        .with("uuid", uuid)
        .with(
            "security",
            field("scy").unwrap_or_else(|| "auto".to_owned()),
        )
        .with("alter_id", alter_id.filter(|&alter_id| alter_id != 0));
    Stream::from(&payload).apply(outbound, "none")
}

fn vless(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    // Its value is the server's public key: the reason leaves it out.
    if uri.query("encryption").is_some_and(|name| name != "none") {
        return lacking("VLESS encryption");
    }
    let flow = one_of("VLESS flow", &["xtls-rprx-vision"], uri.query("flow"))?;
    let outbound = server("vless", uri)?
        .with("uuid", credential(uri)?)
        .with("flow", flow);
    Stream::of(uri).apply(outbound, "none")
}

fn trojan(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let outbound = server("trojan", uri)?.with("password", credential(uri)?);
    Stream::of(uri).apply(outbound, "tls")
}

/// AnyTLS, over TLS alone: it has no transport and no REALITY.
fn anytls(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let outbound = server("anytls", uri)?.with("password", credential(uri)?);
    let stream = Stream {
        network: None,
        header_type: None,
        security: None,
        ..Stream::of(uri)
    };
    stream.apply(outbound, "tls")
}

fn hysteria2(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    // Hopping ports are in the authority, `443,20000-30000`, or in `mport`.
    let ports = uri.port_text().ok_or(Unsupported::Malformed("no port"))?;
    let port = uri.port();
    let hopping = uri.query("mport").or(port.is_none().then_some(ports));
    let obfs = one_of("Hysteria 2 obfs", &["salamander"], uri.query("obfs"))?
        .map(|kind| {
            uri.query("obfs-password")
                .map(|password| json!({ "type": kind, "password": password }))
                .ok_or(Unsupported::Malformed("salamander without its password"))
        })
        .transpose()?;
    Ok(to("hysteria2", uri.host())?
        .with("server_port", port)
        .with("server_ports", hopping.map(hops).transpose()?)
        .with("password", uri.user())
        .with("obfs", obfs)
        .with("tls", quic_tls(uri, &["sni", "peer"])?))
}

fn hysteria(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    one_of("Hysteria over", &["udp"], uri.query("protocol"))?;
    let mbps = |name: &str| {
        uri.query(name)
            .and_then(|mbps| mbps.parse::<u32>().ok())
            .ok_or(Unsupported::Malformed("no upmbps and downmbps"))
    };
    let is_obfuscated = uri.query("obfs").is_none_or(|obfs| obfs == "xplus");
    Ok(server("hysteria", uri)?
        .with("up_mbps", mbps("upmbps")?)
        .with("down_mbps", mbps("downmbps")?)
        .with("auth_str", uri.query("auth"))
        .with("obfs", uri.query("obfsParam").filter(|_| is_obfuscated))
        .with("tls", quic_tls(uri, &["peer", "sni"])?))
}

fn tuic(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let (uuid, password) = uri
        .user_pair()
        .ok_or(Unsupported::Malformed("no uuid:password"))?;
    let congestion_control = one_of(
        "TUIC congestion control",
        &["cubic", "new_reno", "bbr"],
        uri.query("congestion_control"),
    )?;
    let udp_relay_mode = one_of(
        "TUIC UDP relay",
        &["native", "quic"],
        uri.query("udp_relay_mode"),
    )?;
    Ok(server("tuic", uri)?
        .with("uuid", uuid)
        .with("password", password)
        .with("congestion_control", congestion_control)
        .with("udp_relay_mode", udp_relay_mode)
        .with("tls", quic_tls(uri, &["sni", "peer"])?))
}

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

/// Hysteria's hopping ports, `443,20000-30000`, as sing-box's ranges.
fn hops(ports: &str) -> Result<Vec<String>, Unsupported> {
    list(ports)
        .iter()
        .map(|range| {
            Ports::parse(range)
                .map(|ports| format!("{}:{}", ports.first, ports.last))
                .ok_or(Unsupported::Malformed("a port range that cannot be read"))
        })
        .collect()
}

/// TLS as the QUIC protocols' links give it, always on; the server's name is
/// the first of `sni_names` in the query.
fn quic_tls(uri: &Uri<'_>, sni_names: &[&str]) -> Result<Object, Unsupported> {
    if uri.query("pinSHA256").is_some() {
        return lacking("certificate pinning by the certificate's hash");
    }
    let is_insecure = ["insecure", "allowInsecure", "allow_insecure"]
        .iter()
        .any(|name| uri.flag(name));
    let server_name = sni_names.iter().find_map(|name| uri.query(name));
    Ok(Object::default()
        .with("enabled", true)
        .with("server_name", server_name)
        .with("insecure", is_insecure.then_some(true))
        .with("disable_sni", uri.flag("disable_sni").then_some(true))
        .with("alpn", uri.query("alpn").map(list)))
}

/// uTLS with `fingerprint`, one sing-box has.
fn utls(fingerprint: &str) -> Result<Value, Unsupported> {
    let fingerprint = fingerprint.to_ascii_lowercase();
    one_of("uTLS fingerprint", &FINGERPRINTS, Some(&fingerprint))
        .map(|fingerprint| json!({ "enabled": true, "fingerprint": fingerprint }))
}

impl Stream {
    /// The stream a URI's query describes.
    fn of(uri: &Uri<'_>) -> Self {
        let owned = |name: &str| uri.query(name).map(str::to_owned);
        Self {
            network: owned("type"),
            header_type: owned("headerType"),
            host: owned("host"),
            path: owned("path"),
            service_name: owned("serviceName"),
            early_data: owned("ed"),
            security: owned("security"),
            sni: owned("sni").or_else(|| owned("peer")),
            alpn: owned("alpn"),
            fingerprint: owned("fp"),
            insecure: uri.flag("allowInsecure") || uri.flag("insecure"),
            public_key: owned("pbk"),
            short_id: owned("sid"),
            ech: uri.query("ech").is_some(),
        }
    }

    /// `outbound` over the stream's transport and TLS; `security` unless
    /// the stream names one.
    fn apply(&self, outbound: Object, security: &str) -> Result<Object, Unsupported> {
        if self.ech {
            return lacking("ECH from a share link");
        }
        let tls = match self.security.as_deref().unwrap_or(security) {
            "" | "none" => None,
            "tls" => Some(self.tls(None)?),
            "reality" => Some(self.tls(Some(self.reality()?))?),
            other => return lacking(format!("security {other}")),
        };
        Ok(outbound
            .with("transport", self.transport()?)
            .with("tls", tls))
    }

    fn transport(&self) -> Result<Option<Object>, Unsupported> {
        let host = self.host.as_deref();
        let path = self.path.as_deref();
        let transport = match self.network.as_deref().unwrap_or("tcp") {
            "tcp" | "raw" => {
                one_of("TCP header", &["none"], self.header_type.as_deref())?;
                return Ok(None);
            }
            "ws" | "websocket" => self.websocket()?,
            "grpc" | "gun" => {
                Object::of("grpc").with("service_name", self.service_name.as_deref().or(path))
            }
            "http" | "h2" => Object::of("http")
                .with("host", host.map(list))
                .with("path", path),
            "httpupgrade" => Object::of("httpupgrade")
                .with("host", host)
                .with("path", path),
            "xhttp" | "splithttp" => return lacking("XHTTP transport"),
            "kcp" | "mkcp" => return lacking("mKCP transport"),
            other => return lacking(format!("{other} transport")),
        };
        Ok(Some(transport))
    }

    fn websocket(&self) -> Result<Object, Unsupported> {
        // Early data in the path, `?ed=2048`, as Xray's links write it, or in
        // the query.
        let path = self.path.as_deref().unwrap_or("/");
        let (path, early_data) = path
            .split_once("?ed=")
            .map_or((path, self.early_data.as_deref()), |(path, size)| {
                (path, Some(size))
            });
        let early_data = early_data
            .map(str::parse::<u32>)
            .transpose()
            .map_err(|_| Unsupported::Malformed("an early data size that is no number"))?;
        Ok(Object::of("ws")
            .with("path", path)
            .with(
                "headers",
                self.host.as_ref().map(|host| json!({ "Host": host })),
            )
            .with("max_early_data", early_data)
            .with(
                "early_data_header_name",
                early_data.map(|_| "Sec-WebSocket-Protocol"),
            ))
    }

    /// TLS, with `reality`, REALITY's part of it, or without.
    fn tls(&self, reality: Option<Object>) -> Result<Object, Unsupported> {
        // REALITY speaks through uTLS alone: Chrome's unless the link names
        // another.
        let fingerprint = self
            .fingerprint
            .as_deref()
            .or(reality.as_ref().map(|_| "chrome"));
        Ok(Object::default()
            .with("enabled", true)
            .with("server_name", self.sni.as_deref())
            .with("insecure", self.insecure.then_some(true))
            .with("alpn", self.alpn.as_deref().map(list))
            .with("utls", fingerprint.map(utls).transpose()?)
            .with("reality", reality))
    }

    fn reality(&self) -> Result<Object, Unsupported> {
        let public_key = self
            .public_key
            .as_deref()
            .ok_or(Unsupported::Malformed("REALITY without its public key"))?;
        Ok(Object::default()
            .with("enabled", true)
            .with("public_key", public_key)
            .with("short_id", self.short_id.as_deref()))
    }
}

/// The stream a VMess payload describes.
impl From<&Payload> for Stream {
    fn from(payload: &Payload) -> Self {
        let field = |key: &str| payload.field(key);
        let network = field("net");
        // v2rayN keeps the header type in `type`, and gRPC's mode there too.
        let header_type = field("type").filter(|_| network.as_deref() != Some("grpc"));
        Self {
            network,
            header_type,
            host: field("host"),
            path: field("path"),
            security: field("tls"),
            sni: field("sni"),
            alpn: field("alpn"),
            fingerprint: field("fp"),
            insecure: field("allowInsecure").is_some_and(|flag| flag == "1" || flag == "true"),
            ..Self::default()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rendered(link: &str) -> Value {
        outbound("n", link).unwrap()
    }

    fn refused(link: &str) -> String {
        outbound("n", link).unwrap_err().to_string()
    }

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

    #[test]
    fn vless_carries_reality_and_vision() {
        assert_eq!(
            rendered(
                "vless://id@hk.example:443?encryption=none&flow=xtls-rprx-vision&security=reality&sni=www.example.com&fp=firefox&pbk=KEY&sid=ab&type=tcp&headerType=none#n"
            ),
            json!({
                "type": "vless", "tag": "n", "server": "hk.example", "server_port": 443,
                "uuid": "id", "flow": "xtls-rprx-vision",
                "tls": {
                    "enabled": true, "server_name": "www.example.com",
                    "utls": { "enabled": true, "fingerprint": "firefox" },
                    "reality": { "enabled": true, "public_key": "KEY", "short_id": "ab" },
                },
            })
        );
        let tls = rendered("vless://id@h.example:443?security=reality&pbk=K");
        assert_eq!(
            tls.pointer("/tls/utls/fingerprint").unwrap(),
            "chrome",
            "REALITY needs uTLS"
        );
    }

    #[test]
    fn vless_left_out_where_sing_box_lacks() {
        assert_eq!(
            refused("vless://id@h.example:443?encryption=mlkem768x25519plus.native.0rtt.x"),
            "sing-box has no VLESS encryption"
        );
        assert_eq!(
            refused("vless://id@h.example:443?type=xhttp&security=tls"),
            "sing-box has no XHTTP transport"
        );
        assert_eq!(
            refused("vless://id@h.example:443?type=kcp"),
            "sing-box has no mKCP transport"
        );
        assert_eq!(
            refused("vless://id@h.example:443?security=tls&fp=unsafe"),
            "sing-box has no uTLS fingerprint unsafe"
        );
        assert_eq!(
            refused("vless://id@h.example:443?security=reality"),
            "the link has REALITY without its public key"
        );
        assert_eq!(refused("vless://id@h.example"), "the link has no port");
    }

    #[test]
    fn transports_are_v2ray_s() {
        let ws = rendered(
            "trojan://pw@t.example:443?type=ws&host=cdn.example&path=%2Fws%3Fed%3D2048&sni=cdn.example&alpn=h2,http/1.1&allowInsecure=1",
        );
        assert_eq!(
            ws,
            json!({
                "type": "trojan", "tag": "n", "server": "t.example", "server_port": 443,
                "password": "pw",
                "transport": {
                    "type": "ws", "path": "/ws", "headers": { "Host": "cdn.example" },
                    "max_early_data": 2048, "early_data_header_name": "Sec-WebSocket-Protocol",
                },
                "tls": {
                    "enabled": true, "server_name": "cdn.example", "insecure": true,
                    "alpn": ["h2", "http/1.1"],
                },
            })
        );
        assert_eq!(
            rendered("vless://id@h.example:443?type=grpc&serviceName=svc&mode=multi")
                .get("transport")
                .unwrap(),
            &json!({ "type": "grpc", "service_name": "svc" })
        );
        assert_eq!(
            rendered("vless://id@h.example:443?type=http&host=a.example,b.example&path=/h")
                .get("transport")
                .unwrap(),
            &json!({ "type": "http", "host": ["a.example", "b.example"], "path": "/h" })
        );
        assert_eq!(
            rendered("vless://id@h.example:443?type=httpupgrade&host=a.example&path=/u")
                .get("transport")
                .unwrap(),
            &json!({ "type": "httpupgrade", "host": "a.example", "path": "/u" })
        );
        // Trojan is TLS unless the link says otherwise.
        assert_eq!(
            rendered("trojan://pw@t.example:443").get("tls").unwrap(),
            &json!({ "enabled": true })
        );
        assert!(
            rendered("trojan://pw@t.example:80?security=none")
                .get("tls")
                .is_none()
        );
    }

    #[test]
    fn vmess_reads_v2rayn_s_payload() {
        // {"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x","aid":0,
        //  "scy":"auto","net":"ws","type":"none","host":"cdn.example",
        //  "path":"/v","tls":"tls","sni":"cdn.example"}
        let payload = base64_encode(
            r#"{"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x","aid":0,"scy":"auto","net":"ws","type":"none","host":"cdn.example","path":"/v","tls":"tls","sni":"cdn.example"}"#,
        );
        assert_eq!(
            rendered(&format!("vmess://{payload}")),
            json!({
                "type": "vmess", "tag": "n", "server": "us.example", "server_port": 443,
                "uuid": "x", "security": "auto",
                "transport": { "type": "ws", "path": "/v", "headers": { "Host": "cdn.example" } },
                "tls": { "enabled": true, "server_name": "cdn.example" },
            })
        );
        let grpc = base64_encode(
            r#"{"add":"g.example","port":8443,"id":"x","aid":"2","net":"grpc","type":"gun","path":"svc","tls":"tls"}"#,
        );
        let grpc = rendered(&format!("vmess://{grpc}"));
        assert_eq!(grpc.get("alter_id").unwrap(), 2);
        assert_eq!(
            grpc.get("transport").unwrap(),
            &json!({ "type": "grpc", "service_name": "svc" })
        );
        assert_eq!(
            rendered("vmess://x@v.example:1?encryption=aes-128-gcm")
                .get("security")
                .unwrap(),
            "aes-128-gcm"
        );
    }

    #[test]
    fn quic_protocols_are_tls_always() {
        assert_eq!(
            rendered(
                "hysteria2://a%3Ab@h.example:443/?sni=s.example&insecure=1&obfs=salamander&obfs-password=o#n"
            ),
            json!({
                "type": "hysteria2", "tag": "n", "server": "h.example", "server_port": 443,
                "password": "a:b",
                "obfs": { "type": "salamander", "password": "o" },
                "tls": { "enabled": true, "server_name": "s.example", "insecure": true },
            })
        );
        let hopping = rendered("hy2://pw@h.example:443,20000-30000");
        assert_eq!(
            hopping.get("server_ports").unwrap(),
            &json!(["443:443", "20000:30000"])
        );
        assert!(hopping.get("server_port").is_none());
        let mport = rendered("hy2://pw@h.example:443?mport=1000-2000");
        assert_eq!(mport.get("server_port").unwrap(), 443);
        assert_eq!(mport.get("server_ports").unwrap(), &json!(["1000:2000"]));
        assert_eq!(
            refused("hy2://pw@h.example:443?pinSHA256=AB"),
            "sing-box has no certificate pinning by the certificate's hash"
        );
        assert_eq!(
            rendered(
                "tuic://u:p@t.example:443?congestion_control=bbr&udp_relay_mode=native&alpn=h3&sni=s.example&allow_insecure=1"
            ),
            json!({
                "type": "tuic", "tag": "n", "server": "t.example", "server_port": 443,
                "uuid": "u", "password": "p", "congestion_control": "bbr",
                "udp_relay_mode": "native",
                "tls": { "enabled": true, "server_name": "s.example", "insecure": true, "alpn": ["h3"] },
            })
        );
        assert_eq!(
            rendered(
                "hysteria://h.example:443?protocol=udp&auth=a&peer=s.example&upmbps=50&downmbps=100&obfsParam=o"
            ),
            json!({
                "type": "hysteria", "tag": "n", "server": "h.example", "server_port": 443,
                "up_mbps": 50, "down_mbps": 100, "auth_str": "a", "obfs": "o",
                "tls": { "enabled": true, "server_name": "s.example" },
            })
        );
        assert_eq!(
            refused("hysteria://h.example:443?protocol=faketcp&upmbps=1&downmbps=1"),
            "sing-box has no Hysteria over faketcp"
        );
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

    /// `text` in standard base64, padded.
    fn base64_encode(text: &str) -> String {
        const ALPHABET: &[u8; 64] =
            b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        text.as_bytes()
            .chunks(3)
            .flat_map(|chunk| {
                let bits = chunk
                    .iter()
                    .fold(0_u32, |bits, &byte| (bits << 8) | u32::from(byte))
                    << (8 * (3 - chunk.len()));
                (0..4).map(move |index| {
                    if index > chunk.len() {
                        '='
                    } else {
                        let sextet = (bits >> (18 - 6 * index)) & 0x3f;
                        char::from(*ALPHABET.get(sextet as usize).unwrap())
                    }
                })
            })
            .collect()
    }
}
