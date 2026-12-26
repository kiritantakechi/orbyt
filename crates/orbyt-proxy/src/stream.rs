//! The transport and the security of a link of the V2Ray family, from a URI's
//! query or a VMess payload, which name them as V2Ray and Xray do.

use crate::{
    nodes::{Unsupported, one_of},
    uri::Uri,
    vmess::Payload,
};

/// What a link says of the connection its protocol goes over.
#[derive(Debug)]
pub(crate) struct Stream {
    /// The transport, by one name for each of them (`transport`).
    pub(crate) network: String,
    pub(crate) header_type: Option<String>,
    pub(crate) host: Option<String>,
    pub(crate) path: Option<String>,
    pub(crate) service_name: Option<String>,
    pub(crate) early_data: Option<String>,
    pub(crate) security: Option<String>,
    pub(crate) sni: Option<String>,
    pub(crate) alpn: Option<String>,
    pub(crate) fingerprint: Option<String>,
    pub(crate) insecure: bool,
    pub(crate) public_key: Option<String>,
    pub(crate) short_id: Option<String>,
    pub(crate) ech: bool,
}

impl Stream {
    /// The stream a URI's query describes.
    pub(crate) fn of(uri: &Uri<'_>) -> Self {
        let owned = |name: &str| uri.query(name).map(str::to_owned);
        Self {
            network: transport(uri.query("type")).to_owned(),
            header_type: owned("headerType"),
            host: owned("host"),
            path: owned("path"),
            service_name: owned("serviceName"),
            early_data: owned("ed"),
            security: owned("security"),
            sni: owned("sni").or_else(|| owned("peer")),
            alpn: owned("alpn"),
            fingerprint: owned("fp"),
            insecure: uri.is_insecure(),
            public_key: owned("pbk"),
            short_id: owned("sid"),
            ech: uri.query("ech").is_some(),
        }
    }

    /// The stream of a URI whose protocol has no transport but its own.
    pub(crate) fn bare_of(uri: &Uri<'_>) -> Self {
        Self {
            network: transport(None).to_owned(),
            header_type: None,
            ..Self::of(uri)
        }
    }

    /// Whether the protocol goes over TCP, or TLS on it, with nothing between.
    pub(crate) fn is_bare(&self) -> bool {
        self.network == "tcp"
    }

    /// Fails when a bare stream is to begin with a header, an HTTP request's,
    /// which no backend sends.
    pub(crate) fn check_header(&self) -> Result<(), Unsupported> {
        let header = self.header_type.as_deref().filter(|_| self.is_bare());
        one_of("TCP header", &["none"], header).map(drop)
    }
}

/// The stream a VMess payload describes.
impl From<&Payload> for Stream {
    fn from(payload: &Payload) -> Self {
        let field = |key: &str| payload.field(key);
        let is_set = |key: &str| field(key).is_some_and(|flag| flag == "1" || flag == "true");
        Self {
            network: transport(field("net").as_deref()).to_owned(),
            // Where gRPC and XHTTP have their mode.
            header_type: field("type"),
            host: field("host"),
            path: field("path"),
            service_name: None,
            early_data: None,
            security: field("tls"),
            sni: field("sni"),
            alpn: field("alpn"),
            fingerprint: field("fp"),
            insecure: is_set("allowInsecure") || is_set("insecure"),
            public_key: None,
            short_id: None,
            ech: false,
        }
    }
}

/// The transport a link calls `name`, TCP unless it says otherwise: some have
/// had several names.
fn transport(name: Option<&str>) -> &str {
    match name {
        None | Some("raw") => "tcp",
        Some("websocket") => "ws",
        Some("gun") => "grpc",
        Some("h2") => "http",
        Some("splithttp") => "xhttp",
        Some(name) => name,
    }
}

#[cfg(test)]
mod tests {
    use orbyt_daemon::Base64;

    use super::*;

    #[test]
    fn a_transport_has_one_name() {
        for (link, network) in [
            ("vless://id@l.example:443", "tcp"),
            ("vless://id@l.example:443?type=raw", "tcp"),
            ("vless://id@l.example:443?type=websocket", "ws"),
            ("vless://id@l.example:443?type=gun", "grpc"),
            ("vless://id@l.example:443?type=h2", "http"),
            ("vless://id@l.example:443?type=splithttp", "xhttp"),
        ] {
            let stream = Stream::of(&Uri::parse(link).unwrap());
            assert_eq!(stream.network, network, "{link}");
            assert_eq!(stream.is_bare(), network == "tcp", "{link}");
        }
    }

    #[test]
    fn a_payload_s_header_and_flags_are_read() {
        let stream = |json: &str| {
            let link = format!("vmess://{}", Base64::encode(json.as_bytes()));
            Stream::from(&Payload::of(&Uri::parse(&link).unwrap()).unwrap())
        };
        let raw = stream(r#"{"net":"raw","type":"http","insecure":"1"}"#);
        assert!(raw.insecure);
        assert_eq!(
            raw.check_header(),
            Err(Unsupported::Lacking("TCP header http".to_owned()))
        );
        let grpc = stream(r#"{"net":"grpc","type":"gun","allowInsecure":"0"}"#);
        assert!(!grpc.insecure);
        assert_eq!(grpc.check_header(), Ok(()));
    }
}
