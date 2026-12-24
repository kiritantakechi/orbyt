//! WS-Discovery's SOAP envelopes: what is read from a probe, a resolve or a
//! metadata request, and the replies, as wsdd and Windows write them.

mod read;
mod write;

use crate::host::{HostName, Workgroup};

/// SOAP 1.2's envelope.
const SOAP: &str = "http://www.w3.org/2003/05/soap-envelope";
/// WS-Addressing of 2004/08, which WS-Discovery of 2005/04 uses.
const WSA: &str = "http://schemas.xmlsoap.org/ws/2004/08/addressing";
/// WS-Discovery of 2005/04, the version Windows speaks.
const WSD: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery";
/// The Devices Profile for Web Services.
const WSDP: &str = "http://schemas.xmlsoap.org/ws/2006/02/devprof";
/// Microsoft's publication namespace, whose `Computer` names a computer.
const PUB: &str = "http://schemas.microsoft.com/windows/pub/2005/07";

/// The types the router is: a device, and a computer.
const TYPES: &str = "wsdp:Device pub:Computer";
/// [`TYPES`] by namespace and local name, as a probe is matched.
const TYPE_NAMES: [(&str, &str); 2] = [(WSDP, "Device"), (PUB, "Computer")];

/// A request read from an envelope.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Request {
    /// The request's message id, which a reply relates to.
    pub(crate) message_id: String,
    /// What it asks.
    pub(crate) kind: Kind,
}

/// What a request asks.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum Kind {
    /// Which target services are of these types; any, when there are none.
    Probe {
        /// The types, as namespace and local name.
        types: Vec<(String, String)>,
        /// Whether the probe names scopes, which the router has none of.
        scoped: bool,
    },
    /// Where the endpoint `address` is.
    Resolve {
        /// The endpoint asked for.
        address: String,
    },
    /// The metadata of the endpoint the request is to.
    Get,
}

impl Request {
    /// Whether a probe matches the router: each type it asks for is one the
    /// router is, and it asks for no scope, as the router is in none
    /// (WS-Discovery §5.3). A probe for no type matches anything.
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

/// The router as its messages describe it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Endpoint {
    /// The endpoint's UUID.
    pub(crate) uuid: String,
    /// The router's name.
    pub(crate) host: HostName,
    /// Its workgroup.
    pub(crate) workgroup: Workgroup,
}

/// The `AppSequence` header of a message a target service sends: when the
/// service started, the run, and the message's place in it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Sequence {
    /// When the service started, in seconds since the epoch.
    pub(crate) instance: u64,
    /// The run's UUID.
    pub(crate) id: String,
    /// The message's number in the run.
    pub(crate) number: u64,
}
