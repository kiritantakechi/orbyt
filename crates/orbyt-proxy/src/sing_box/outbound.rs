//! A node's outbound for sing-box, built from its share link (sing-box-backend
//! D6). A link that asks for something sing-box cannot do is left out, with
//! the reason, rather than dialed differently.

use serde_json::{Map, Value, json};

use crate::{base64, uri::Uri};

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
pub(crate) enum Unsupported {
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
pub(crate) fn outbound(tag: &str, link: &str) -> Result<Value, Unsupported> {
    let uri = Uri::parse(link).ok_or(Unsupported::Malformed("no scheme"))?;
    let mut map = match uri.scheme() {
        "ss" => shadowsocks(link, &uri)?,
        "vmess" => vmess(link, &uri)?,
        "vless" => vless(&uri)?,
        "trojan" => trojan(&uri)?,
        "hysteria2" | "hy2" => hysteria2(&uri)?,
        "hysteria" => hysteria(&uri)?,
        "tuic" => tuic(&uri)?,
        "anytls" => anytls(&uri)?,
        "socks" | "socks5" | "socks4" | "socks4a" => socks(&uri)?,
        other => return Err(Unsupported::Scheme(other.to_owned())),
    };
    map.insert("tag".to_owned(), Value::from(tag));
    Ok(Value::Object(map))
}

/// An outbound of `kind`, to the link's server and port.
fn server(kind: &str, uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let port = uri.port().ok_or(Unsupported::Malformed("no port"))?;
    at(kind, uri.host(), port)
}

/// An outbound of `kind`, to `host` and `port`.
fn at(kind: &str, host: &str, port: u16) -> Result<Map<String, Value>, Unsupported> {
    if host.is_empty() {
        return Err(Unsupported::Malformed("no server"));
    }
    let mut map = Map::new();
    map.insert("type".to_owned(), Value::from(kind));
    map.insert("server".to_owned(), Value::from(host));
    map.insert("server_port".to_owned(), Value::from(port));
    Ok(map)
}

/// The link's user information, decoded, which the protocol needs.
fn credential(uri: &Uri<'_>) -> Result<String, Unsupported> {
    uri.user()
        .filter(|user| !user.is_empty())
        .ok_or(Unsupported::Malformed("no credential"))
}

/// `key` set to `value` when there is one.
fn put(map: &mut Map<String, Value>, key: &str, value: Option<impl Into<Value>>) {
    if let Some(value) = value {
        map.insert(key.to_owned(), value.into());
    }
}

/// A comma-separated list, its items trimmed.
fn list(text: &str) -> Vec<String> {
    text.split(',')
        .map(str::trim)
        .filter(|item| !item.is_empty())
        .map(str::to_owned)
        .collect()
}

// Shadowsocks: SIP002, its user information base64 or percent-encoded, or
// the legacy form, the whole of method:password@host:port in base64.
fn shadowsocks(link: &str, uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let (method, password, mut map) = uri
        .raw_user()
        .map_or_else(|| legacy_shadowsocks(link), |raw| sip002(uri, raw))?;
    let method = method.to_ascii_lowercase();
    if !CIPHERS.contains(&method.as_str()) {
        return Err(Unsupported::Feature(format!("Shadowsocks cipher {method}")));
    }
    map.insert("method".to_owned(), Value::from(method));
    map.insert("password".to_owned(), Value::from(password));
    if let Some(plugin) = uri.query("plugin") {
        let (name, options) = plugin.split_once(';').unwrap_or((plugin, ""));
        let name = match name {
            "obfs-local" | "simple-obfs" => "obfs-local",
            "v2ray-plugin" => "v2ray-plugin",
            other => return Err(Unsupported::Feature(format!("Shadowsocks plugin {other}"))),
        };
        map.insert("plugin".to_owned(), Value::from(name));
        put(
            &mut map,
            "plugin_opts",
            (!options.is_empty()).then_some(options),
        );
    }
    Ok(map)
}

/// A SIP002 link's method, password and server.
fn sip002(uri: &Uri<'_>, raw: &str) -> Result<(String, String, Map<String, Value>), Unsupported> {
    let user = base64::decode(raw)
        .and_then(|bytes| String::from_utf8(bytes).ok())
        .filter(|user| user.contains(':'))
        .or_else(|| uri.user())
        .unwrap_or_default();
    let (method, password) = user
        .split_once(':')
        .ok_or(Unsupported::Malformed("no method:password"))?;
    Ok((
        method.to_owned(),
        password.to_owned(),
        server("shadowsocks", uri)?,
    ))
}

/// A legacy link's method, password and server.
fn legacy_shadowsocks(link: &str) -> Result<(String, String, Map<String, Value>), Unsupported> {
    let encoded = link
        .split_once("://")
        .map_or("", |(_, rest)| rest)
        .split(['#', '?', '/'])
        .next()
        .unwrap_or_default();
    let decoded = base64::decode(encoded)
        .and_then(|bytes| String::from_utf8(bytes).ok())
        .ok_or(Unsupported::Malformed("no SIP002 or legacy form"))?;
    let (user, server) = decoded
        .rsplit_once('@')
        .ok_or(Unsupported::Malformed("no server"))?;
    let (method, password) = user
        .split_once(':')
        .ok_or(Unsupported::Malformed("no method:password"))?;
    let server = format!("ss://{server}");
    let inner = Uri::parse(&server).ok_or(Unsupported::Malformed("no server"))?;
    let port = inner.port().ok_or(Unsupported::Malformed("no port"))?;
    Ok((
        method.to_owned(),
        password.to_owned(),
        at("shadowsocks", inner.host(), port)?,
    ))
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

impl Stream {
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

    /// The transport and TLS of the stream into `map`; `security` unless
    /// the stream names one.
    fn apply(self, map: &mut Map<String, Value>, security: &str) -> Result<(), Unsupported> {
        if self.ech {
            return Err(Unsupported::Feature("ECH from a share link".to_owned()));
        }
        let transport = self.transport()?;
        put(map, "transport", transport);
        let tls = match self.security.as_deref().unwrap_or(security) {
            "" | "none" => None,
            "tls" => Some(self.tls(false)?),
            "reality" => Some(self.tls(true)?),
            other => return Err(Unsupported::Feature(format!("security {other}"))),
        };
        put(map, "tls", tls);
        Ok(())
    }

    fn transport(&self) -> Result<Option<Value>, Unsupported> {
        let host = self.host.as_deref();
        let path = self.path.as_deref();
        Ok(Some(match self.network.as_deref().unwrap_or("tcp") {
            "tcp" | "raw" => {
                return match self.header_type.as_deref() {
                    None | Some("none") => Ok(None),
                    Some(other) => Err(Unsupported::Feature(format!("TCP header {other}"))),
                };
            }
            "ws" | "websocket" => {
                // Early data in the path, `?ed=2048`, as Xray's links write
                // it, or in the query.
                let (path, early) = path.map_or(("/", None), |path| {
                    path.split_once("?ed=")
                        .map_or((path, None), |(path, early)| (path, Some(early)))
                });
                let early = early.or(self.early_data.as_deref());
                let mut ws = Map::new();
                ws.insert("type".to_owned(), Value::from("ws"));
                ws.insert("path".to_owned(), Value::from(path));
                put(&mut ws, "headers", host.map(|host| json!({ "Host": host })));
                if let Some(early) = early {
                    let bytes: u32 = early.parse().map_err(|_| {
                        Unsupported::Malformed("an early data size that is no number")
                    })?;
                    ws.insert("max_early_data".to_owned(), Value::from(bytes));
                    ws.insert(
                        "early_data_header_name".to_owned(),
                        Value::from("Sec-WebSocket-Protocol"),
                    );
                }
                Value::Object(ws)
            }
            "grpc" | "gun" => {
                let mut grpc = Map::new();
                grpc.insert("type".to_owned(), Value::from("grpc"));
                put(
                    &mut grpc,
                    "service_name",
                    self.service_name.as_deref().or(path),
                );
                Value::Object(grpc)
            }
            "http" | "h2" => {
                let mut http = Map::new();
                http.insert("type".to_owned(), Value::from("http"));
                put(&mut http, "host", host.map(list));
                put(&mut http, "path", path);
                Value::Object(http)
            }
            "httpupgrade" => {
                let mut upgrade = Map::new();
                upgrade.insert("type".to_owned(), Value::from("httpupgrade"));
                put(&mut upgrade, "host", host);
                put(&mut upgrade, "path", path);
                Value::Object(upgrade)
            }
            "xhttp" | "splithttp" => {
                return Err(Unsupported::Feature("XHTTP transport".to_owned()));
            }
            "kcp" | "mkcp" => return Err(Unsupported::Feature("mKCP transport".to_owned())),
            other => return Err(Unsupported::Feature(format!("{other} transport"))),
        }))
    }

    fn tls(&self, reality: bool) -> Result<Value, Unsupported> {
        let mut tls = Map::new();
        tls.insert("enabled".to_owned(), Value::Bool(true));
        put(&mut tls, "server_name", self.sni.as_deref());
        if self.insecure {
            tls.insert("insecure".to_owned(), Value::Bool(true));
        }
        put(&mut tls, "alpn", self.alpn.as_deref().map(list));
        // REALITY speaks through uTLS alone: Chrome's unless the link names
        // another.
        let fingerprint = self.fingerprint.as_deref().or(reality.then_some("chrome"));
        put(&mut tls, "utls", fingerprint.map(utls).transpose()?);
        if reality {
            let public_key = self
                .public_key
                .as_deref()
                .ok_or(Unsupported::Malformed("REALITY without its public key"))?;
            let mut options = Map::new();
            options.insert("enabled".to_owned(), Value::Bool(true));
            options.insert("public_key".to_owned(), Value::from(public_key));
            put(&mut options, "short_id", self.short_id.as_deref());
            tls.insert("reality".to_owned(), Value::Object(options));
        }
        Ok(Value::Object(tls))
    }
}

/// uTLS with `fingerprint`, one sing-box has.
fn utls(fingerprint: &str) -> Result<Value, Unsupported> {
    let fingerprint = fingerprint.to_ascii_lowercase();
    if FINGERPRINTS.contains(&fingerprint.as_str()) {
        Ok(json!({ "enabled": true, "fingerprint": fingerprint }))
    } else {
        Err(Unsupported::Feature(format!(
            "uTLS fingerprint {fingerprint}"
        )))
    }
}

// VMess: v2rayN's base64 JSON payload, or a URI as VLESS's.
fn vmess(link: &str, uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let encoded = link
        .split_once("://")
        .map_or("", |(_, rest)| rest)
        .split('#')
        .next()
        .unwrap_or_default();
    let Some(payload) = base64::decode(encoded)
        .and_then(|bytes| serde_json::from_slice::<Map<String, Value>>(&bytes).ok())
    else {
        let mut map = server("vmess", uri)?;
        map.insert("uuid".to_owned(), Value::from(credential(uri)?));
        map.insert(
            "security".to_owned(),
            Value::from(uri.query("encryption").unwrap_or("auto")),
        );
        Stream::of(uri).apply(&mut map, "none")?;
        return Ok(map);
    };
    // The payload's values are strings, or numbers as some providers write
    // them.
    let field = |key: &str| match payload.get(key) {
        Some(Value::String(text)) => Some(text.trim().to_owned()).filter(|text| !text.is_empty()),
        Some(Value::Number(number)) => Some(number.to_string()),
        Some(Value::Bool(flag)) => Some(flag.to_string()),
        Some(_) | None => None,
    };
    let port = field("port")
        .and_then(|port| port.parse().ok())
        .ok_or(Unsupported::Malformed("no port"))?;
    let mut map = at("vmess", &field("add").unwrap_or_default(), port)?;
    let uuid = field("id").ok_or(Unsupported::Malformed("no credential"))?;
    map.insert("uuid".to_owned(), Value::from(uuid));
    map.insert(
        "security".to_owned(),
        Value::from(field("scy").unwrap_or_else(|| "auto".to_owned())),
    );
    let alter_id = field("aid").map_or(Ok(0), |aid| {
        aid.parse::<u16>()
            .map_err(|_| Unsupported::Malformed("an alterId that is no number"))
    })?;
    if alter_id != 0 {
        map.insert("alter_id".to_owned(), Value::from(alter_id));
    }
    let network = field("net");
    let grpc = matches!(network.as_deref(), Some("grpc"));
    let stream = Stream {
        // v2rayN keeps the header type in `type`, and gRPC's mode there too.
        header_type: field("type").filter(|_| !grpc),
        network,
        host: field("host"),
        path: field("path"),
        security: field("tls"),
        sni: field("sni"),
        alpn: field("alpn"),
        fingerprint: field("fp"),
        insecure: field("allowInsecure").is_some_and(|flag| flag == "1" || flag == "true"),
        ..Stream::default()
    };
    stream.apply(&mut map, "none")?;
    Ok(map)
}

fn vless(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let mut map = server("vless", uri)?;
    map.insert("uuid".to_owned(), Value::from(credential(uri)?));
    match uri.query("encryption") {
        None | Some("none") => {}
        Some(_) => return Err(Unsupported::Feature("VLESS encryption".to_owned())),
    }
    match uri.query("flow") {
        None => {}
        Some(flow @ "xtls-rprx-vision") => {
            map.insert("flow".to_owned(), Value::from(flow));
        }
        Some(other) => return Err(Unsupported::Feature(format!("VLESS flow {other}"))),
    }
    Stream::of(uri).apply(&mut map, "none")?;
    Ok(map)
}

fn trojan(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let mut map = server("trojan", uri)?;
    map.insert("password".to_owned(), Value::from(credential(uri)?));
    Stream::of(uri).apply(&mut map, "tls")?;
    Ok(map)
}

/// TLS as the QUIC protocols' links give it, always on.
fn quic_tls(uri: &Uri<'_>, sni_names: &[&str]) -> Result<Value, Unsupported> {
    if uri.query("pinSHA256").is_some() {
        return Err(Unsupported::Feature(
            "certificate pinning by the certificate's hash".to_owned(),
        ));
    }
    let mut tls = Map::new();
    tls.insert("enabled".to_owned(), Value::Bool(true));
    put(
        &mut tls,
        "server_name",
        sni_names.iter().find_map(|name| uri.query(name)),
    );
    if uri.flag("insecure") || uri.flag("allowInsecure") || uri.flag("allow_insecure") {
        tls.insert("insecure".to_owned(), Value::Bool(true));
    }
    if uri.flag("disable_sni") {
        tls.insert("disable_sni".to_owned(), Value::Bool(true));
    }
    put(&mut tls, "alpn", uri.query("alpn").map(list));
    Ok(Value::Object(tls))
}

/// Hysteria's hopping ports, `443,20000-30000`, as sing-box's ranges.
fn hops(ports: &str) -> Result<Vec<String>, Unsupported> {
    list(ports)
        .iter()
        .map(|range| {
            let (first, last) = range.split_once('-').unwrap_or((range, range));
            first
                .trim()
                .parse::<u16>()
                .ok()
                .zip(last.trim().parse::<u16>().ok())
                .filter(|(first, last)| first <= last)
                .map(|(first, last)| format!("{first}:{last}"))
                .ok_or(Unsupported::Malformed("a port range that cannot be read"))
        })
        .collect()
}

fn hysteria2(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let ports = uri.port_text().ok_or(Unsupported::Malformed("no port"))?;
    // Hopping ports in the authority, `443,20000-30000`, or in `mport`.
    let mut map = match (ports.parse::<u16>().ok(), uri.query("mport")) {
        (Some(port), None) => at("hysteria2", uri.host(), port)?,
        (port, hopping) => {
            let ranges = hops(hopping.unwrap_or(ports))?;
            let mut map = at("hysteria2", uri.host(), port.unwrap_or_default())?;
            if port.is_none() {
                map.remove("server_port");
            }
            map.insert("server_ports".to_owned(), Value::from(ranges));
            map
        }
    };
    put(
        &mut map,
        "password",
        uri.user().filter(|user| !user.is_empty()),
    );
    match uri.query("obfs") {
        None => {}
        Some("salamander") => {
            let password = uri
                .query("obfs-password")
                .ok_or(Unsupported::Malformed("salamander without its password"))?;
            map.insert(
                "obfs".to_owned(),
                json!({ "type": "salamander", "password": password }),
            );
        }
        Some(other) => return Err(Unsupported::Feature(format!("Hysteria 2 obfs {other}"))),
    }
    map.insert("tls".to_owned(), quic_tls(uri, &["sni", "peer"])?);
    Ok(map)
}

fn hysteria(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    match uri.query("protocol") {
        None | Some("udp") => {}
        Some(other) => return Err(Unsupported::Feature(format!("Hysteria over {other}"))),
    }
    let mut map = server("hysteria", uri)?;
    let mbps = |name: &str| {
        uri.query(name)
            .and_then(|mbps| mbps.parse::<u32>().ok())
            .ok_or(Unsupported::Malformed("no upmbps and downmbps"))
    };
    map.insert("up_mbps".to_owned(), Value::from(mbps("upmbps")?));
    map.insert("down_mbps".to_owned(), Value::from(mbps("downmbps")?));
    put(&mut map, "auth_str", uri.query("auth"));
    put(
        &mut map,
        "obfs",
        uri.query("obfsParam")
            .filter(|_| uri.query("obfs").is_none_or(|obfs| obfs == "xplus")),
    );
    map.insert("tls".to_owned(), quic_tls(uri, &["peer", "sni"])?);
    Ok(map)
}

fn tuic(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let mut map = server("tuic", uri)?;
    let user = credential(uri)?;
    let (uuid, password) = user
        .split_once(':')
        .ok_or(Unsupported::Malformed("no uuid:password"))?;
    map.insert("uuid".to_owned(), Value::from(uuid));
    map.insert("password".to_owned(), Value::from(password));
    match uri.query("congestion_control") {
        None => {}
        Some(control @ ("cubic" | "new_reno" | "bbr")) => {
            map.insert("congestion_control".to_owned(), Value::from(control));
        }
        Some(other) => {
            return Err(Unsupported::Feature(format!(
                "TUIC congestion control {other}"
            )));
        }
    }
    match uri.query("udp_relay_mode") {
        None => {}
        Some(mode @ ("native" | "quic")) => {
            map.insert("udp_relay_mode".to_owned(), Value::from(mode));
        }
        Some(other) => return Err(Unsupported::Feature(format!("TUIC UDP relay {other}"))),
    }
    map.insert("tls".to_owned(), quic_tls(uri, &["sni", "peer"])?);
    Ok(map)
}

fn anytls(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let mut map = server("anytls", uri)?;
    map.insert("password".to_owned(), Value::from(credential(uri)?));
    // TLS alone: AnyTLS has no transport and no REALITY.
    let stream = Stream {
        network: None,
        header_type: None,
        security: Some("tls".to_owned()),
        ..Stream::of(uri)
    };
    stream.apply(&mut map, "tls")?;
    Ok(map)
}

fn socks(uri: &Uri<'_>) -> Result<Map<String, Value>, Unsupported> {
    let mut map = server("socks", uri)?;
    let version = match uri.scheme() {
        "socks4" => "4",
        "socks4a" => "4a",
        _ => "5",
    };
    map.insert("version".to_owned(), Value::from(version));
    // user:password, which some clients write in base64.
    let user = uri.raw_user().map(|raw| {
        base64::decode(raw)
            .and_then(|bytes| String::from_utf8(bytes).ok())
            .filter(|user| user.contains(':'))
            .or_else(|| uri.user())
            .unwrap_or_default()
    });
    if let Some(user) = user.filter(|user| !user.is_empty()) {
        let (name, password) = user
            .split_once(':')
            .map_or((user.as_str(), None), |(name, password)| {
                (name, Some(password))
            });
        map.insert("username".to_owned(), Value::from(name));
        put(&mut map, "password", password);
    }
    Ok(map)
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
