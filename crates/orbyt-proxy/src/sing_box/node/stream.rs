//! A link's transport and TLS, as V2Ray and Xray name them.

use serde_json::{Value, json};

use super::{Unsupported, lacking, list, one_of};
use crate::{sing_box::object::Object, uri::Uri, vmess::Payload};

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

/// A V2Ray-family link's transport and security, from a URI's query or a
/// VMess payload: the names are V2Ray's and Xray's.
#[derive(Debug, Default)]
pub(super) struct Stream {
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
    /// The stream a URI's query describes.
    pub(super) fn of(uri: &Uri<'_>) -> Self {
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

    /// The stream of a URI whose protocol has TLS alone, neither a transport
    /// nor REALITY.
    pub(super) fn tls_of(uri: &Uri<'_>) -> Self {
        Self {
            network: None,
            header_type: None,
            security: None,
            ..Self::of(uri)
        }
    }

    /// `outbound` over the stream's transport and TLS; `security` unless
    /// the stream names one.
    pub(super) fn apply(&self, outbound: Object, security: &str) -> Result<Object, Unsupported> {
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

/// uTLS with `fingerprint`, one sing-box has.
fn utls(fingerprint: &str) -> Result<Value, Unsupported> {
    let fingerprint = fingerprint.to_ascii_lowercase();
    one_of("uTLS fingerprint", &FINGERPRINTS, Some(&fingerprint))
        .map(|fingerprint| json!({ "enabled": true, "fingerprint": fingerprint }))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::super::tests::rendered;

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
}
