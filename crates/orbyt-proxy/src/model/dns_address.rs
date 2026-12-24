//! A DNS server's address: `scheme://host[:port][/path][?tls_server_name=…]`
//! (sing-box-backend D7).

use std::{
    fmt,
    net::{Ipv4Addr, Ipv6Addr},
};

use crate::{text, uri::Uri, word::Word};

/// A DNS server's address, parsed whole. It displays as it was written.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct DnsAddress {
    pub(crate) scheme: DnsScheme,
    /// An address, without an IPv6 address's brackets, or a name.
    pub(crate) host: String,
    /// The port, if the address gives one: the scheme's otherwise.
    pub(crate) port: Option<u16>,
    /// The path of an HTTP scheme, if the address gives one.
    pub(crate) path: Option<String>,
    /// The name TLS asks the server for, if it is not the host.
    pub(crate) tls_server_name: Option<String>,
}

/// How a DNS server is asked. Closed: the schemes both backends have.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum DnsScheme {
    Udp,
    Tcp,
    /// UDP, and TCP for an answer too long for UDP.
    TcpUdp,
    Tls,
    Https,
    H3,
    Quic,
}

/// Why an address is no DNS server's.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(crate) enum DnsAddressError {
    #[error("one of {} followed by :// and a host", DnsScheme::list())]
    Form,
    #[error("the scheme is none of {}", DnsScheme::list())]
    Scheme,
    #[error("{0:?} is no address or name (an IPv6 address goes in brackets)")]
    Host(String),
    #[error("{0:?} is no port")]
    Port(String),
    #[error("a path goes with https and h3")]
    Path,
    #[error("the path has a % that starts no escape, %XX")]
    Escape,
    #[error("tls_server_name goes with tls, https, h3 and quic")]
    NoTls,
    #[error("tls_server_name {0:?} is no name")]
    ServerName(String),
    #[error("{0:?} is no setting of a DNS server")]
    Setting(String),
}

impl DnsAddress {
    /// `text` as an address.
    ///
    /// # Errors
    ///
    /// When it is not of the form, or a part does not go with the scheme.
    pub(crate) fn parse(text: &str) -> Result<Self, DnsAddressError> {
        let uri = Some(text)
            .filter(|text| text::is_quotable(text) && !text.contains(['#', '@']))
            .filter(|text| !text.contains(char::is_whitespace))
            .and_then(Uri::parse)
            .ok_or(DnsAddressError::Form)?;
        let scheme = DnsScheme::from_word(uri.scheme()).ok_or(DnsAddressError::Scheme)?;
        let host = uri.host();
        let is_host = if host.contains(':') {
            host.parse::<Ipv6Addr>().is_ok() && text.contains('[')
        } else {
            host.parse::<Ipv4Addr>().is_ok() || text::is_host_name(host)
        };
        if !is_host {
            return Err(DnsAddressError::Host(host.to_owned()));
        }
        let port = uri
            .port_text()
            .map(|port| {
                text::parse_port(port).ok_or_else(|| DnsAddressError::Port(port.to_owned()))
            })
            .transpose()?;
        let path = Some(uri.path()).filter(|path| !path.is_empty());
        if path.is_some() && !scheme.is_http() {
            return Err(DnsAddressError::Path);
        }
        if !text::has_whole_escapes(uri.path()) {
            return Err(DnsAddressError::Escape);
        }
        if let Some((other, _)) = uri.pairs().find(|(name, _)| *name != "tls_server_name") {
            return Err(DnsAddressError::Setting(other.to_owned()));
        }
        let tls_server_name = uri.pairs().map(|(_, value)| value).last();
        match tls_server_name {
            Some(_) if !scheme.is_tls() => return Err(DnsAddressError::NoTls),
            Some(name) if !text::is_host_name(name) => {
                return Err(DnsAddressError::ServerName(name.to_owned()));
            }
            Some(_) | None => {}
        }
        Ok(Self {
            scheme,
            host: host.to_owned(),
            port,
            path: path.map(str::to_owned),
            tls_server_name: tls_server_name.map(str::to_owned),
        })
    }
}

impl fmt::Display for DnsAddress {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "{}://", self.scheme.as_str())?;
        if self.host.contains(':') {
            write!(formatter, "[{}]", self.host)?;
        } else {
            formatter.write_str(&self.host)?;
        }
        if let Some(port) = self.port {
            write!(formatter, ":{port}")?;
        }
        if let Some(path) = &self.path {
            formatter.write_str(path)?;
        }
        if let Some(name) = &self.tls_server_name {
            write!(formatter, "?tls_server_name={name}")?;
        }
        Ok(())
    }
}

impl DnsScheme {
    /// Whether the queries go over TLS, or QUIC's.
    const fn is_tls(self) -> bool {
        match self {
            Self::Tls | Self::Https | Self::H3 | Self::Quic => true,
            Self::Udp | Self::Tcp | Self::TcpUdp => false,
        }
    }

    /// Whether the queries go over HTTP, which has a path.
    const fn is_http(self) -> bool {
        match self {
            Self::Https | Self::H3 => true,
            Self::Udp | Self::Tcp | Self::TcpUdp | Self::Tls | Self::Quic => false,
        }
    }
}

/// The scheme as the model and honk spell it.
impl Word for DnsScheme {
    const ALL: &'static [Self] = &[
        Self::Udp,
        Self::Tcp,
        Self::TcpUdp,
        Self::Tls,
        Self::Https,
        Self::H3,
        Self::Quic,
    ];

    fn as_str(self) -> &'static str {
        match self {
            Self::Udp => "udp",
            Self::Tcp => "tcp",
            Self::TcpUdp => "tcp+udp",
            Self::Tls => "tls",
            Self::Https => "https",
            Self::H3 => "h3",
            Self::Quic => "quic",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn addresses_display_as_they_were_written() {
        for text in [
            "udp://8.8.8.8",
            "tcp+udp://[2620:fe::fe]:53",
            "tls://dns.example:853?tls_server_name=dns.example",
            "https://1.1.1.1/dns-query?tls_server_name=cloudflare-dns.com",
        ] {
            assert_eq!(DnsAddress::parse(text).unwrap().to_string(), text);
        }
    }

    #[test]
    fn others_are_refused() {
        let cases = [
            ("8.8.8.8", DnsAddressError::Form),
            ("udp://it's", DnsAddressError::Form),
            ("doh://8.8.8.8", DnsAddressError::Scheme),
            (
                "udp://2001:db8::1",
                DnsAddressError::Host("2001:db8:".to_owned()),
            ),
            ("tls://8.8.8.8:0", DnsAddressError::Port("0".to_owned())),
            ("tls://8.8.8.8/dns-query", DnsAddressError::Path),
            ("https://8.8.8.8/%zz", DnsAddressError::Escape),
            (
                "udp://8.8.8.8?tls_server_name=dns.google",
                DnsAddressError::NoTls,
            ),
            (
                "tls://8.8.8.8?tls_server_name=a%20b",
                DnsAddressError::ServerName("a b".to_owned()),
            ),
            (
                "https://8.8.8.8/q?ecs=1",
                DnsAddressError::Setting("ecs".to_owned()),
            ),
        ];
        for (text, error) in cases {
            assert_eq!(DnsAddress::parse(text), Err(error), "{text:?}");
        }
        assert_eq!(
            DnsAddressError::Scheme.to_string(),
            "the scheme is none of udp, tcp, tcp+udp, tls, https, h3, quic"
        );
    }
}
