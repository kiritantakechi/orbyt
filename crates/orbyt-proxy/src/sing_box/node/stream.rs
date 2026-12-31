//! A link's transport and TLS, as sing-box takes them.

use serde_json::{Value, json};

use super::list;
use crate::{
    nodes::{Unsupported, lacking, one_of},
    reality::Reality,
    sing_box::object::Object,
    stream::Stream,
    text,
};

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

impl Stream {
    /// `outbound` over the stream's transport and TLS; `security` unless
    /// the stream names one.
    pub(super) fn apply(&self, outbound: Object, security: &str) -> Result<Object, Unsupported> {
        let tls = match self.security.as_deref().unwrap_or(security) {
            "none" => None,
            "tls" => Some(self.tls(None)?),
            "reality" => {
                let reality = Reality::parse(self.public_key.as_deref(), self.short_id.as_deref())?;
                Some(self.tls(Some(reality))?)
            }
            other => return lacking(format!("security {other}")),
        };
        Ok(outbound
            .with("transport", self.transport()?)
            .with("tls", tls))
    }

    fn transport(&self) -> Result<Option<Object>, Unsupported> {
        let host = self.host.as_deref();
        self.check_header()?;
        let transport = match self.network.as_str() {
            "tcp" => return Ok(None),
            "ws" => self.websocket()?,
            "grpc" => {
                let service = self.service_name.as_deref().or(self.path.as_deref());
                Object::of("grpc").with("service_name", service)
            }
            "http" => Object::of("http")
                .with("host", host.map(list))
                .with("path", self.path()?.0),
            "httpupgrade" => Object::of("httpupgrade")
                .with("host", host)
                .with("path", self.path()?.0),
            other => return lacking(format!("{other} transport")),
        };
        Ok(Some(transport))
    }

    /// The path that the transport's requests have, and how much early data
    /// goes with them, which Xray's links keep in the path's query,
    /// `?ed=2048`, or in the link's.
    fn path(&self) -> Result<(Option<&str>, Option<u32>), Unsupported> {
        let (path, query) = match self.path.as_deref() {
            Some(path) => {
                let (path, query) = path.split_once('?').unwrap_or((path, ""));
                (Some(path), query)
            }
            None => (None, ""),
        };
        if !path.is_none_or(text::has_whole_escapes) {
            return Err(Unsupported::Malformed("a path that cannot be read"));
        }
        let mut early_data = self.early_data.as_deref();
        for setting in query.split('&').filter(|setting| !setting.is_empty()) {
            match setting.strip_prefix("ed=") {
                Some(size) => early_data = Some(size),
                // sing-box would ask for a path with a `?` in its name.
                None => return lacking("path with a query"),
            }
        }
        let early_data = early_data
            .map(str::parse::<u32>)
            .transpose()
            .map_err(|_| Unsupported::Malformed("an early data size that cannot be read"))?;
        Ok((path, early_data))
    }

    fn websocket(&self) -> Result<Object, Unsupported> {
        let (path, early_data) = self.path()?;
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

    /// TLS, REALITY's or not.
    fn tls(&self, reality: Option<Reality<'_>>) -> Result<Object, Unsupported> {
        // REALITY speaks through uTLS alone: Chrome's unless the link names
        // another.
        let fingerprint = self
            .fingerprint
            .as_deref()
            .filter(|&fingerprint| fingerprint != "none")
            .or(reality.as_ref().map(|_| "chrome"));
        let reality = reality.map(|reality| {
            Object::default()
                .with("enabled", true)
                .with("public_key", reality.public_key)
                .with("short_id", reality.short_id)
        });
        // An upgrade is HTTP/1.1's. sing-box offers that alone when nothing is
        // said, and a server offered h2 as well would choose h2.
        let alpn = self
            .alpn
            .as_deref()
            .filter(|_| !matches!(self.network.as_str(), "ws" | "httpupgrade"));
        Ok(Object::default()
            .with("enabled", true)
            .with("server_name", self.server_name())
            .with("insecure", self.insecure.then_some(true))
            .with("alpn", alpn.map(list))
            .with("utls", fingerprint.map(utls).transpose()?)
            .with("reality", reality))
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
                "type": "trojan", "server": "t.example", "server_port": 443,
                "password": "pw",
                "transport": {
                    "type": "ws", "path": "/ws", "headers": { "Host": "cdn.example" },
                    "max_early_data": 2048, "early_data_header_name": "Sec-WebSocket-Protocol",
                },
                "tls": {
                    "enabled": true, "server_name": "cdn.example", "insecure": true,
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
        // The certificate is that of the site a CDN is asked for.
        assert_eq!(
            rendered("trojan://pw@t.example:443?type=ws&host=cdn.example:8443")
                .pointer("/tls/server_name")
                .unwrap(),
            "cdn.example"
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
