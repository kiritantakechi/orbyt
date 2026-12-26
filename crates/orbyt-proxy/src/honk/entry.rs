//! The entry of a node in honk's configuration, and what honk knows the node
//! by: it ignores an entry whose node another before it has, with a line in
//! its log, and has no node of that name then.

use std::hash::{Hash, Hasher};

use super::node;
use crate::{nodes::Unsupported, stream::Stream, uri::Uri, vmess::Payload};

/// The port of a link without one.
const PORT: &str = "443";
/// The settings that honk knows a VLESS node by, beside those of its stream,
/// each with the value that says no more than its absence.
const VLESS: [(&str, &str); 10] = [
    ("flow", ""),
    ("xtls", "0"),
    ("encryption", "none"),
    ("packetEncoding", "auto"),
    ("udp", "1"),
    ("mux", "off"),
    ("padding", ""),
    ("concurrency", ""),
    ("xudpConcurrency", ""),
    ("xudpProxyUDP443", ""),
];
/// A Hysteria 2 node's.
const HYSTERIA2: [(&str, &str); 1] = [("obfs-password", "")];
/// Those of XHTTP, whichever protocol is over it.
const XHTTP: [(&str, &str); 2] = [("mode", ""), ("extra", "")];

/// A link as honk takes it. Two of one node are equal, though they may differ
/// in how the node is dialed: whether its certificate is checked, say.
#[derive(Debug, Clone)]
pub(super) struct Entry {
    link: String,
    node: Identity,
}

/// What honk knows a node by.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
struct Identity {
    protocol: String,
    server: Server,
    settings: Vec<(&'static str, String)>,
}

/// Where a node is, and as whom it is dialed.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
struct Server {
    host: String,
    port: String,
    user: Option<String>,
}

impl Entry {
    /// The entry of `link`.
    ///
    /// # Errors
    ///
    /// When honk does not have what the link asks for, or cannot read it.
    pub(super) fn new(link: &str) -> Result<Self, Unsupported> {
        let link = node::dialable(link)?;
        let uri = Uri::parse(&link).ok_or(Unsupported::Malformed("no scheme"))?;
        let node = Identity::of(&uri);
        Ok(Self { link, node })
    }

    pub(super) fn link(&self) -> &str {
        &self.link
    }
}

impl PartialEq for Entry {
    fn eq(&self, other: &Self) -> bool {
        self.node == other.node
    }
}

impl Eq for Entry {}

impl Hash for Entry {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.node.hash(state);
    }
}

impl Identity {
    fn of(uri: &Uri<'_>) -> Self {
        let (server, stream) = match Payload::of(uri) {
            Some(payload) => (Server::from(&payload), Stream::from(&payload)),
            None => (Server::from(uri), Stream::of(uri)),
        };
        let (protocol, own) = match uri.scheme() {
            "hy2" | "hysteria2" => ("hysteria2", HYSTERIA2.as_slice()),
            "vless" => ("vless", VLESS.as_slice()),
            scheme => (scheme, [].as_slice()),
        };
        let is_plain = protocol == "vless" && stream.security.as_deref() == Some("none");
        let of_xhttp = if stream.network == "xhttp" {
            XHTTP.as_slice()
        } else {
            &[]
        };
        let settings = own.iter().chain(of_xhttp).filter_map(|&(name, default)| {
            let value = uri.query(name).filter(|&value| value != default)?;
            Some((name, value.to_owned()))
        });
        Self {
            protocol: protocol.to_owned(),
            server,
            settings: settings
                .chain(is_plain.then(|| ("security", "none".to_owned())))
                .chain(of_stream(stream))
                .collect(),
        }
    }
}

/// What honk knows a node by of its `stream`. A host that the transport has
/// no use for is the name of the server's certificate.
fn of_stream(stream: Stream) -> impl Iterator<Item = (&'static str, String)> {
    let (host, sni) = if matches!(stream.network.as_str(), "ws" | "xhttp") {
        (stream.host, stream.sni)
    } else {
        (None, stream.sni.or(stream.host))
    };
    let path = stream.path.filter(|_| stream.network != "tcp");
    [
        ("type", Some(stream.network)),
        ("path", stream.service_name.or(path)),
        ("host", host),
        ("sni", sni),
        ("alpn", stream.alpn),
        ("pbk", stream.public_key),
        ("sid", stream.short_id),
    ]
    .into_iter()
    .filter_map(|(name, value)| Some((name, value?)))
}

/// The server of a link whose address is in its URI. One that hops from port
/// to port is known by the first.
impl From<&Uri<'_>> for Server {
    fn from(uri: &Uri<'_>) -> Self {
        let port = uri.port_text().unwrap_or(PORT);
        Self {
            host: uri.host().to_owned(),
            port: port.split([',', '-']).next().unwrap_or(PORT).to_owned(),
            user: uri.user(),
        }
    }
}

impl From<&Payload> for Server {
    fn from(payload: &Payload) -> Self {
        Self {
            host: payload.field("add").unwrap_or_default(),
            port: payload.field("port").unwrap_or_else(|| PORT.to_owned()),
            user: payload.field("id"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "00000000-0000-4000-8000-000000000001";

    fn is_one(link: &str, other: &str) -> bool {
        Entry::new(link).unwrap() == Entry::new(other).unwrap()
    }

    #[test]
    fn a_node_is_known_by_its_server_and_its_connection() {
        let vless = |settings: &str| format!("vless://{ID}@l.example:443?{settings}");
        for (link, other) in [
            (
                "hy2://pw@h.example:443".to_owned(),
                "hysteria2://pw@h.example:443,20000-30000?insecure=1".to_owned(),
            ),
            (
                format!("vless://{ID}@l.example?security=tls"),
                vless("fp=chrome&type=raw&security=tls&encryption=none"),
            ),
            (
                vless(
                    "security=reality&pbk=AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8&sid=01&sni=a.example",
                ),
                vless("sid=01&pbk=AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8&peer=a.example"),
            ),
        ] {
            assert!(is_one(&link, &other), "{link} and {other}");
        }
        let link = vless("security=tls&type=ws&path=/a");
        for other in [
            format!("vless://{ID}@l.example:8443?security=tls&type=ws&path=/a"),
            format!("trojan://{ID}@l.example:443?type=ws&path=/a"),
            vless("security=none&type=ws&path=/a"),
            vless("security=tls&type=ws&path=/b"),
            vless("security=tls&type=ws&path=/a&sni=a.example"),
            vless("security=tls&type=ws&path=/a&alpn=h2"),
            vless("security=tls&type=ws&path=/a&packetEncoding=xudp"),
            vless("security=tls&path=/a"),
        ] {
            assert!(!is_one(&link, &other), "{link} and {other}");
        }
    }
}
