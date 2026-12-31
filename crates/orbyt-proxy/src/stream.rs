//! The transport and the security of a link of the V2Ray family, from a URI's
//! query or a VMess payload, which name them as V2Ray and Xray do.

use crate::{
    nodes::{Unsupported, one_of},
    reality::Reality,
    text,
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
    /// `tls`, `reality` or `none`, by its name or by what else the link says
    /// (`security`); the protocol's own unless the link says any.
    pub(crate) security: Option<String>,
    pub(crate) sni: Option<String>,
    pub(crate) alpn: Option<String>,
    pub(crate) fingerprint: Option<String>,
    pub(crate) insecure: bool,
    pub(crate) public_key: Option<String>,
    pub(crate) short_id: Option<String>,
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
            security: security(uri).map(str::to_owned),
            sni: owned("sni").or_else(|| owned("peer")),
            alpn: owned("alpn"),
            fingerprint: owned("fp"),
            insecure: uri.is_insecure(),
            public_key: owned("pbk"),
            short_id: owned("sid"),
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

    /// Whether the link asks for TLS, REALITY's or not.
    pub(crate) fn is_over_tls(&self) -> bool {
        self.security.as_deref().is_some_and(|name| name != "none")
    }

    /// The name the server's certificate is to have, unless it is the
    /// server's own: the first `host`, which a CDN tells its sites apart by,
    /// where the link has no `sni`.
    pub(crate) fn server_name(&self) -> Option<&str> {
        self.sni.as_deref().or_else(|| {
            let host = self.host.as_deref()?.split(',').next()?.trim();
            Some(text::host_of(host)).filter(|host| !host.is_empty())
        })
    }

    /// Fails when one of the link's `tls=` cannot be read, or says otherwise
    /// than the rest of the link.
    pub(crate) fn check_tls_flags(&self, uri: &Uri<'_>) -> Result<(), Unsupported> {
        uri.pairs()
            .filter(|&(name, value)| name == "tls" && !value.is_empty())
            .try_for_each(|(_, value)| match text::parse_flag(value) {
                None => Err(Unsupported::Malformed("a TLS setting that cannot be read")),
                Some(is_on) if is_on != self.is_over_tls() => {
                    Err(Unsupported::Malformed("conflicting TLS settings"))
                }
                Some(_) => Ok(()),
            })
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
            insecure: payload.is_insecure(),
            public_key: None,
            short_id: None,
        }
    }
}

/// The security a URI's query names: by `security`, or else by REALITY's
/// settings or by Shadowrocket's switch, `tls=1` or `tls=0`.
fn security<'a>(uri: &'a Uri<'_>) -> Option<&'a str> {
    uri.query("security").or_else(|| {
        if Reality::is_in(uri) {
            return Some("reality");
        }
        let is_on = text::parse_flag(uri.query("tls")?)?;
        Some(if is_on { "tls" } else { "none" })
    })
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
    fn security_is_named_or_follows_from_the_link() {
        for (settings, security) in [
            ("", None),
            ("security=tls&pbk=x", Some("tls")),
            ("security=none", Some("none")),
            ("pbk=x", Some("reality")),
            ("sid=ab&tls=1", Some("reality")),
            ("spx=%2F", Some("reality")),
            ("tls=1", Some("tls")),
            ("security=&tls=TRUE", Some("tls")),
            ("tls=0", Some("none")),
            ("tls=yes", None),
        ] {
            let link = format!("vless://id@l.example:443?{settings}");
            let stream = Stream::of(&Uri::parse(&link).unwrap());
            assert_eq!(stream.security.as_deref(), security, "{link}");
            assert_eq!(
                stream.is_over_tls(),
                security.is_some_and(|name| name != "none"),
                "{link}"
            );
        }
    }

    #[test]
    fn tls_flags_agree_with_the_rest() {
        for (settings, said) in [
            ("security=tls", None),
            ("security=tls&tls=1&tls=", None),
            ("security=none&tls=false", None),
            ("pbk=x&tls=true", None),
            ("tls=0", None),
            ("tls=yes", Some("a TLS setting that cannot be read")),
            ("tls=1&tls=2", Some("a TLS setting that cannot be read")),
            ("tls=1&tls=0", Some("conflicting TLS settings")),
            ("security=none&tls=1", Some("conflicting TLS settings")),
            ("security=tls&tls=0", Some("conflicting TLS settings")),
            ("pbk=x&tls=0", Some("conflicting TLS settings")),
        ] {
            let link = format!("vless://id@l.example:443?{settings}");
            let uri = Uri::parse(&link).unwrap();
            assert_eq!(
                Stream::of(&uri).check_tls_flags(&uri).err(),
                said.map(Unsupported::Malformed),
                "{link}"
            );
        }
    }

    #[test]
    fn the_certificate_s_name_is_the_link_s_sni_or_host() {
        for (settings, name) in [
            ("", None),
            ("sni=s.example&host=cdn.example", Some("s.example")),
            ("peer=s.example&host=cdn.example", Some("s.example")),
            ("host=cdn.example:8443", Some("cdn.example")),
            ("host=a.example,%20b.example", Some("a.example")),
            ("host=[2001:db8::1]:443", Some("2001:db8::1")),
            ("host=,", None),
        ] {
            let link = format!("trojan://pw@l.example:443?{settings}");
            let stream = Stream::of(&Uri::parse(&link).unwrap());
            assert_eq!(stream.server_name(), name, "{link}");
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
        assert!(stream(r#"{"allowInsecure":"0","allow_insecure":"True"}"#).insecure);
        let grpc = stream(r#"{"net":"grpc","type":"gun","allowInsecure":"0"}"#);
        assert!(!grpc.insecure);
        assert_eq!(grpc.check_header(), Ok(()));
    }
}
