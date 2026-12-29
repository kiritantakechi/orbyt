//! WS-Discovery 2005/04 and WS-Transfer SOAP 1.2 data model compatible with
//! Windows `WSDAPI` and `wsdd`.

mod read;
mod write;

use crate::host::{HostName, Workgroup};

/// SOAP 1.2 envelope namespace.
const SOAP: &str = "http://www.w3.org/2003/05/soap-envelope";
/// WS-Addressing 2004/08 namespace used by WS-Discovery 2005/04.
const WSA: &str = "http://schemas.xmlsoap.org/ws/2004/08/addressing";
/// WS-Discovery 2005/04 namespace spoken by Windows clients.
const WSD: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery";
/// Devices Profile for Web Services (DPWS) namespace.
const WSDP: &str = "http://schemas.xmlsoap.org/ws/2006/02/devprof";
/// Microsoft publication namespace defining `pub:Computer`.
const PUB: &str = "http://schemas.microsoft.com/windows/pub/2005/07";

/// Space-separated `QName`s advertised in `<wsd:Types>`.
const TYPES: &str = "wsdp:Device pub:Computer";
/// Expanded `(namespace_uri, local_name)` pairs corresponding to [`TYPES`].
const TYPE_NAMES: [(&str, &str); 2] = [(WSDP, "Device"), (PUB, "Computer")];

/// Parsed WS-Discovery or WS-Transfer SOAP request.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Request {
    /// Non-empty `<wsa:MessageID>` echoed as `<wsa:RelatesTo>` in replies.
    pub(crate) message_id: String,
    pub(crate) kind: Kind,
}

/// Operation requested by an incoming SOAP envelope.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum Kind {
    /// WS-Discovery `Probe` querying target services matching `types` and scopes.
    Probe {
        /// Validated `(namespace_uri, local_name)` type pairs (empty when
        /// `<wsd:Types>` is omitted or contains no tokens).
        types: Vec<(String, String)>,
        /// `true` when the probe requires one or more non-empty scopes.
        scoped: bool,
    },
    /// WS-Discovery `Resolve` looking up `XAddrs` for `address`.
    Resolve { address: String },
    /// WS-Transfer `Get` requesting device/host metadata.
    Get,
}

impl Request {
    /// Returns `true` if `self` is an unscoped `Probe` whose requested types
    /// are all implemented by this router (WS-Discovery §5.3).
    pub(crate) fn matches_the_router(&self) -> bool {
        match &self.kind {
            Kind::Probe { types, scoped } => {
                !scoped
                    && types.iter().all(|(namespace, name)| {
                        TYPE_NAMES.contains(&(namespace.as_str(), name.as_str()))
                    })
            }
            Kind::Resolve { .. } | Kind::Get => false,
        }
    }
}

/// Router identity serialized into WS-Discovery and WS-MetadataExchange replies.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Endpoint {
    pub(crate) uuid: String,
    pub(crate) host: HostName,
    pub(crate) workgroup: Workgroup,
}

/// WS-Discovery `<wsd:AppSequence>` state ordering multicast and unicast
/// messages from a target service instance.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Sequence {
    /// Service start timestamp in seconds since the Unix epoch.
    pub(crate) instance: u64,
    /// Random UUID identifying this message sequence.
    pub(crate) id: String,
    /// Monotonically increasing 1-based message counter within the sequence.
    pub(crate) number: u64,
}
