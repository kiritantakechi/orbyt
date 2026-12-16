//! WS-Discovery's SOAP envelopes: what is read from a probe, a resolve or a
//! metadata request, and the replies, as wsdd and Windows write them.

use std::fmt::Write as _;

use quick_xml::{
    NsReader,
    escape::{escape, resolve_predefined_entity},
    events::Event,
    name::{Namespace, QName, ResolveResult},
};

use crate::host::{Label, Workgroup};

/// SOAP 1.2's envelope.
const SOAP: &str = "http://www.w3.org/2003/05/soap-envelope";
/// WS-Addressing of 2004/08, which WS-Discovery of 2005/04 uses.
const WSA: &str = "http://schemas.xmlsoap.org/ws/2004/08/addressing";
/// WS-Discovery of 2005/04, the version Windows speaks.
const WSD: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery";
/// The Devices Profile for Web Services.
const WSDP: &str = "http://schemas.xmlsoap.org/ws/2006/02/devprof";
/// WS-MetadataExchange.
const WSX: &str = "http://schemas.xmlsoap.org/ws/2004/09/mex";
/// Microsoft's PnP-X.
const PNPX: &str = "http://schemas.microsoft.com/windows/pnpx/2005/10";
/// Microsoft's publication namespace, whose `Computer` names a computer.
const PUB: &str = "http://schemas.microsoft.com/windows/pub/2005/07";

/// Where a message to every target service goes.
const TO_DISCOVERY: &str = "urn:schemas-xmlsoap-org:ws:2005:04:discovery";
/// Where a reply goes: back to whoever sent the request.
const TO_ANONYMOUS: &str = "http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous";

const ACTION_HELLO: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Hello";
const ACTION_BYE: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Bye";
const ACTION_PROBE: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe";
const ACTION_PROBE_MATCHES: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/ProbeMatches";
const ACTION_RESOLVE: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Resolve";
const ACTION_RESOLVE_MATCHES: &str =
    "http://schemas.xmlsoap.org/ws/2005/04/discovery/ResolveMatches";
const ACTION_GET: &str = "http://schemas.xmlsoap.org/ws/2004/09/transfer/Get";
const ACTION_GET_RESPONSE: &str = "http://schemas.xmlsoap.org/ws/2004/09/transfer/GetResponse";

/// The types the router is: a device, and a computer.
const TYPES: &str = "wsdp:Device pub:Computer";
/// [`TYPES`] by namespace and local name, as a probe is matched.
const TYPE_NAMES: [(&str, &str); 2] = [(WSDP, "Device"), (PUB, "Computer")];

/// A request read from an envelope.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Request {
    /// The request's message id, which a reply relates to.
    pub(crate) message_id: String,
    /// Who the request is for.
    pub(crate) to: Option<String>,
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

/// Where in an envelope the reader is, as far as it matters.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Field {
    Action,
    MessageId,
    To,
    Types,
    Address,
}

/// Reads the request in `xml`; anything that is not a probe, a resolve or a
/// metadata request, or is not well-formed, is `None`.
pub(crate) fn read(xml: &str) -> Option<Request> {
    let mut reader = NsReader::from_str(xml);
    let mut path: Vec<(String, String)> = Vec::new();
    let mut texts: Vec<(Field, String)> = Vec::new();
    let mut types = Vec::new();
    let mut scoped = false;
    loop {
        let (namespace, event) = reader.read_resolved_event().ok()?;
        match event {
            Event::Start(start) => {
                path.push((
                    namespace_of(&namespace),
                    start.local_name().as_ref().to_owned(),
                ));
                if let Some(field) = field(&path) {
                    texts.push((field, String::new()));
                }
                scoped |= is(
                    &path,
                    &[
                        (SOAP, "Envelope"),
                        (SOAP, "Body"),
                        (WSD, "Probe"),
                        (WSD, "Scopes"),
                    ],
                );
            }
            Event::Empty(empty) => {
                path.push((
                    namespace_of(&namespace),
                    empty.local_name().as_ref().to_owned(),
                ));
                scoped |= is(
                    &path,
                    &[
                        (SOAP, "Envelope"),
                        (SOAP, "Body"),
                        (WSD, "Probe"),
                        (WSD, "Scopes"),
                    ],
                );
                path.pop();
            }
            Event::End(_) => {
                path.pop();
            }
            Event::Text(text) => {
                let text = text.xml10_content();
                if field(&path) == Some(Field::Types) {
                    let resolver = reader.resolver();
                    types.extend(text.split_ascii_whitespace().filter_map(|qname| {
                        let qname = QName(qname);
                        match resolver.resolve_prefix(qname.prefix(), true) {
                            ResolveResult::Bound(Namespace(namespace)) => {
                                Some((namespace.to_owned(), qname.local_name().as_ref().to_owned()))
                            }
                            ResolveResult::Unbound | ResolveResult::Unknown(_) => None,
                        }
                    }));
                } else if let Some((_, value)) = texts.last_mut().filter(|_| field(&path).is_some())
                {
                    value.push_str(&text);
                }
            }
            Event::GeneralRef(reference) => {
                let resolved = match reference.resolve_char_ref().ok()? {
                    Some(character) => character.to_string(),
                    None => resolve_predefined_entity(&reference.xml10_content())?.to_owned(),
                };
                if let Some((_, value)) = texts.last_mut().filter(|_| field(&path).is_some()) {
                    value.push_str(&resolved);
                }
            }
            Event::Eof => break,
            Event::CData(_)
            | Event::Comment(_)
            | Event::Decl(_)
            | Event::PI(_)
            | Event::DocType(_) => {}
        }
    }
    let text = |wanted| {
        texts
            .iter()
            .find_map(|(field, value)| (*field == wanted).then(|| value.trim().to_owned()))
    };
    let kind = match text(Field::Action)?.as_str() {
        ACTION_PROBE => Kind::Probe { types, scoped },
        ACTION_RESOLVE => Kind::Resolve {
            address: text(Field::Address)?,
        },
        ACTION_GET => Kind::Get,
        _ => return None,
    };
    Some(Request {
        message_id: text(Field::MessageId)?,
        to: text(Field::To),
        kind,
    })
}

fn namespace_of(namespace: &ResolveResult<'_>) -> String {
    match namespace {
        ResolveResult::Bound(Namespace(namespace)) => (*namespace).to_owned(),
        ResolveResult::Unbound | ResolveResult::Unknown(_) => String::new(),
    }
}

fn is(path: &[(String, String)], wanted: &[(&str, &str)]) -> bool {
    path.len() == wanted.len()
        && path
            .iter()
            .zip(wanted)
            .all(|((namespace, name), (want_namespace, want_name))| {
                namespace == want_namespace && name == want_name
            })
}

fn field(path: &[(String, String)]) -> Option<Field> {
    const HEADER: [(&str, &str); 2] = [(SOAP, "Envelope"), (SOAP, "Header")];
    const BODY: [(&str, &str); 2] = [(SOAP, "Envelope"), (SOAP, "Body")];
    let in_header = |name| is(path, &[HEADER[0], HEADER[1], (WSA, name)]);
    if in_header("Action") {
        Some(Field::Action)
    } else if in_header("MessageID") {
        Some(Field::MessageId)
    } else if in_header("To") {
        Some(Field::To)
    } else if is(path, &[BODY[0], BODY[1], (WSD, "Probe"), (WSD, "Types")]) {
        Some(Field::Types)
    } else if is(
        path,
        &[
            BODY[0],
            BODY[1],
            (WSD, "Resolve"),
            (WSA, "EndpointReference"),
            (WSA, "Address"),
        ],
    ) {
        Some(Field::Address)
    } else {
        None
    }
}

/// The router as its messages describe it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Endpoint {
    /// The endpoint's UUID.
    pub(crate) uuid: String,
    /// The router's name.
    pub(crate) host: Label,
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

/// The header of a message: who it is to, what it is, its id, what it
/// answers, and its place in the run.
#[derive(Debug, Clone, Copy)]
struct Header<'a> {
    to: &'a str,
    action: &'a str,
    message_id: &'a str,
    relates_to: Option<&'a str>,
    sequence: Option<&'a Sequence>,
}

fn envelope(header: Header<'_>, body: &str) -> String {
    let mut xml = format!(
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\
         <soap:Envelope xmlns:soap=\"{SOAP}\" xmlns:wsa=\"{WSA}\" xmlns:wsd=\"{WSD}\" \
         xmlns:wsdp=\"{WSDP}\" xmlns:wsx=\"{WSX}\" xmlns:pnpx=\"{PNPX}\" xmlns:pub=\"{PUB}\">\
         <soap:Header><wsa:To>{}</wsa:To><wsa:Action>{}</wsa:Action>\
         <wsa:MessageID>urn:uuid:{}</wsa:MessageID>",
        escape(header.to),
        escape(header.action),
        escape(header.message_id),
    );
    if let Some(relates_to) = header.relates_to {
        // Writing to a String cannot fail.
        let _infallible = write!(xml, "<wsa:RelatesTo>{}</wsa:RelatesTo>", escape(relates_to));
    }
    if let Some(sequence) = header.sequence {
        let _infallible = write!(
            xml,
            "<wsd:AppSequence InstanceId=\"{}\" SequenceId=\"urn:uuid:{}\" MessageNumber=\"{}\"/>",
            sequence.instance,
            escape(&sequence.id),
            sequence.number
        );
    }
    let _infallible = write!(
        xml,
        "</soap:Header><soap:Body>{body}</soap:Body></soap:Envelope>"
    );
    xml
}

fn endpoint_reference(endpoint: &Endpoint) -> String {
    format!(
        "<wsa:EndpointReference><wsa:Address>urn:uuid:{}</wsa:Address></wsa:EndpointReference>",
        escape(&endpoint.uuid)
    )
}

/// The endpoint's reference, types, addresses and metadata version, which
/// Hello, ProbeMatch and ResolveMatch share.
fn description(endpoint: &Endpoint, xaddrs: Option<&str>) -> String {
    let xaddrs = xaddrs.map_or_else(String::new, |xaddrs| {
        format!("<wsd:XAddrs>{}</wsd:XAddrs>", escape(xaddrs))
    });
    format!(
        "{}<wsd:Types>{TYPES}</wsd:Types>{xaddrs}<wsd:MetadataVersion>1</wsd:MetadataVersion>",
        endpoint_reference(endpoint)
    )
}

/// The Hello the router multicasts when it starts.
pub(crate) fn hello(
    endpoint: &Endpoint,
    xaddrs: &str,
    message_id: &str,
    sequence: &Sequence,
) -> String {
    let header = Header {
        to: TO_DISCOVERY,
        action: ACTION_HELLO,
        message_id,
        relates_to: None,
        sequence: Some(sequence),
    };
    envelope(
        header,
        &format!(
            "<wsd:Hello>{}</wsd:Hello>",
            description(endpoint, Some(xaddrs))
        ),
    )
}

/// The Bye the router multicasts when it stops.
pub(crate) fn bye(endpoint: &Endpoint, message_id: &str, sequence: &Sequence) -> String {
    let header = Header {
        to: TO_DISCOVERY,
        action: ACTION_BYE,
        message_id,
        relates_to: None,
        sequence: Some(sequence),
    };
    envelope(
        header,
        &format!("<wsd:Bye>{}</wsd:Bye>", endpoint_reference(endpoint)),
    )
}

/// The router's answer to `probe`.
pub(crate) fn probe_matches(
    endpoint: &Endpoint,
    probe: &Request,
    message_id: &str,
    sequence: &Sequence,
) -> String {
    let header = Header {
        to: TO_ANONYMOUS,
        action: ACTION_PROBE_MATCHES,
        message_id,
        relates_to: Some(&probe.message_id),
        sequence: Some(sequence),
    };
    let body = format!(
        "<wsd:ProbeMatches><wsd:ProbeMatch>{}</wsd:ProbeMatch></wsd:ProbeMatches>",
        description(endpoint, None)
    );
    envelope(header, &body)
}

/// The router's answer to `resolve`.
pub(crate) fn resolve_matches(
    endpoint: &Endpoint,
    resolve: &Request,
    xaddrs: &str,
    message_id: &str,
    sequence: &Sequence,
) -> String {
    let header = Header {
        to: TO_ANONYMOUS,
        action: ACTION_RESOLVE_MATCHES,
        message_id,
        relates_to: Some(&resolve.message_id),
        sequence: Some(sequence),
    };
    let body = format!(
        "<wsd:ResolveMatches><wsd:ResolveMatch>{}</wsd:ResolveMatch></wsd:ResolveMatches>",
        description(endpoint, Some(xaddrs))
    );
    envelope(header, &body)
}

/// The router's metadata, which Windows reads for the name and workgroup it
/// shows: the answer to `get`.
pub(crate) fn get_response(endpoint: &Endpoint, get: &Request, message_id: &str) -> String {
    let header = Header {
        to: TO_ANONYMOUS,
        action: ACTION_GET_RESPONSE,
        message_id,
        relates_to: Some(&get.message_id),
        sequence: None,
    };
    let host = escape(endpoint.host.as_str());
    let uuid = escape(&endpoint.uuid);
    let workgroup = escape(endpoint.workgroup.as_str());
    let body = format!(
        "<wsx:Metadata>\
         <wsx:MetadataSection Dialect=\"{WSDP}/ThisDevice\"><wsdp:ThisDevice>\
         <wsdp:FriendlyName>WSD Device {host}</wsdp:FriendlyName>\
         <wsdp:FirmwareVersion>1.0</wsdp:FirmwareVersion><wsdp:SerialNumber>1</wsdp:SerialNumber>\
         </wsdp:ThisDevice></wsx:MetadataSection>\
         <wsx:MetadataSection Dialect=\"{WSDP}/ThisModel\"><wsdp:ThisModel>\
         <wsdp:Manufacturer>Orbyt</wsdp:Manufacturer><wsdp:ModelName>Orbyt</wsdp:ModelName>\
         <pnpx:DeviceCategory>Computers</pnpx:DeviceCategory>\
         </wsdp:ThisModel></wsx:MetadataSection>\
         <wsx:MetadataSection Dialect=\"{WSDP}/Relationship\">\
         <wsdp:Relationship Type=\"{WSDP}/host\"><wsdp:Host>{}\
         <wsdp:Types>pub:Computer</wsdp:Types><wsdp:ServiceId>urn:uuid:{uuid}</wsdp:ServiceId>\
         <pub:Computer>{host}/Workgroup:{workgroup}</pub:Computer>\
         </wsdp:Host></wsdp:Relationship></wsx:MetadataSection>\
         </wsx:Metadata>",
        endpoint_reference(endpoint)
    );
    envelope(header, &body)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A probe as Windows 11 sends it.
    const PROBE: &str = r#"<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:wsd="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:wsdp="http://schemas.xmlsoap.org/ws/2006/02/devprof"><soap:Header><wsa:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</wsa:To><wsa:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</wsa:Action><wsa:MessageID>urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc</wsa:MessageID></soap:Header><soap:Body><wsd:Probe><wsd:Types>wsdp:Device</wsd:Types></wsd:Probe></soap:Body></soap:Envelope>"#;

    fn endpoint() -> Endpoint {
        Endpoint {
            uuid: "12345678-1234-8234-9234-123456789abc".to_owned(),
            host: Label::try_from("Orbyt".to_owned()).unwrap(),
            workgroup: Workgroup::try_from("HOME_LAN".to_owned()).unwrap(),
        }
    }

    fn sequence() -> Sequence {
        Sequence {
            instance: 1,
            id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa".to_owned(),
            number: 7,
        }
    }

    #[test]
    fn probe_for_a_device_reads_so() {
        let probe = read(PROBE).unwrap();
        assert_eq!(
            probe.message_id,
            "urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc"
        );
        assert_eq!(
            probe.kind,
            Kind::Probe {
                types: vec![(WSDP.to_owned(), "Device".to_owned())],
                scoped: false
            }
        );
        assert!(probe.matches_the_router());
    }

    #[test]
    fn probe_for_a_printer_is_not_for_the_router() {
        let printer = PROBE
            .replace("wsdp:Device", "prn:PrinterServiceType")
            .replace(
                "<wsd:Types>",
                "<wsd:Types xmlns:prn=\"http://schemas.microsoft.com/windows/2006/08/wdp/print\">",
            );
        assert!(!read(&printer).unwrap().matches_the_router());
    }

    #[test]
    fn probe_for_a_computer_matches() {
        let computer = PROBE.replace("wsdp:Device", "pub:Computer").replace(
            "<wsd:Types>",
            "<wsd:Types xmlns:pub=\"http://schemas.microsoft.com/windows/pub/2005/07\">",
        );
        assert!(read(&computer).unwrap().matches_the_router());
    }

    #[test]
    fn probe_for_no_type_matches() {
        let any = PROBE.replace("<wsd:Types>wsdp:Device</wsd:Types>", "");
        assert!(read(&any).unwrap().matches_the_router());
    }

    #[test]
    fn probe_for_a_device_and_a_printer_is_not_for_the_router() {
        let both = PROBE
            .replace("wsdp:Device", "wsdp:Device prn:PrinterServiceType")
            .replace(
                "<wsd:Types>",
                "<wsd:Types xmlns:prn=\"http://schemas.microsoft.com/windows/2006/08/wdp/print\">",
            );
        assert!(!read(&both).unwrap().matches_the_router());
    }

    #[test]
    fn probe_type_reads_by_namespace_not_prefix() {
        let renamed = PROBE
            .replace("wsdp:", "dp:")
            .replace("xmlns:wsdp=", "xmlns:dp=");
        assert!(read(&renamed).unwrap().matches_the_router());
    }

    #[test]
    fn probe_with_scopes_is_not_for_the_router() {
        let scoped = PROBE.replace(
            "</wsd:Types>",
            "</wsd:Types><wsd:Scopes>ldap:///ou=x</wsd:Scopes>",
        );
        assert!(!read(&scoped).unwrap().matches_the_router());
    }

    #[test]
    fn resolve_reads_its_address() {
        let resolve = PROBE.replace("/Probe</wsa:Action>", "/Resolve</wsa:Action>").replace(
            "<wsd:Probe><wsd:Types>wsdp:Device</wsd:Types></wsd:Probe>",
            "<wsd:Resolve><wsa:EndpointReference><wsa:Address>urn:uuid:abc</wsa:Address></wsa:EndpointReference></wsd:Resolve>",
        );
        assert_eq!(
            read(&resolve).unwrap().kind,
            Kind::Resolve {
                address: "urn:uuid:abc".to_owned()
            }
        );
    }

    #[test]
    fn other_action_reads_as_nothing() {
        assert_eq!(
            read(&PROBE.replace("/Probe</wsa:Action>", "/Hello</wsa:Action>")),
            None
        );
    }

    #[test]
    fn malformed_xml_reads_as_nothing() {
        assert_eq!(read("<soap:Envelope><unclosed>"), None);
        assert_eq!(read("not xml"), None);
    }

    #[test]
    fn replies_read_back_as_well_formed() {
        let probe = read(PROBE).unwrap();
        let replies = [
            hello(&endpoint(), "http://10.0.0.1:5357/x", "m1", &sequence()),
            bye(&endpoint(), "m2", &sequence()),
            probe_matches(&endpoint(), &probe, "m3", &sequence()),
            resolve_matches(
                &endpoint(),
                &probe,
                "http://10.0.0.1:5357/x",
                "m4",
                &sequence(),
            ),
            get_response(&endpoint(), &probe, "m5"),
        ];
        for reply in replies {
            let mut reader = NsReader::from_str(&reply);
            while !matches!(reader.read_event().unwrap(), Event::Eof) {}
        }
    }

    #[test]
    fn metadata_names_the_computer_and_its_workgroup() {
        let get = get_response(&endpoint(), &read(PROBE).unwrap(), "m5");
        assert!(get.contains("<pub:Computer>Orbyt/Workgroup:HOME_LAN</pub:Computer>"));
        assert!(get.contains(
            "<wsa:RelatesTo>urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc</wsa:RelatesTo>"
        ));
    }
}
