//! Reading a request out of its envelope.

use quick_xml::{
    NsReader,
    escape::resolve_predefined_entity,
    events::Event,
    name::{Namespace, NamespaceResolver, QName, ResolveResult},
};

use super::{Kind, Request, SOAP, WSA, WSD};

const ACTION_PROBE: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe";
const ACTION_RESOLVE: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Resolve";
const ACTION_GET: &str = "http://schemas.xmlsoap.org/ws/2004/09/transfer/Get";

/// The text an envelope holds that a request is made of.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Field {
    Action,
    MessageId,
    Types,
    Address,
}

/// An element's place in an envelope: the namespace and local name of each
/// element down to it.
type Path<'a> = &'a [(&'a str, &'a str)];

/// Where each [`Field`] is.
const FIELDS: [(Field, Path<'_>); 4] = [
    (
        Field::Action,
        &[(SOAP, "Envelope"), (SOAP, "Header"), (WSA, "Action")],
    ),
    (
        Field::MessageId,
        &[(SOAP, "Envelope"), (SOAP, "Header"), (WSA, "MessageID")],
    ),
    (
        Field::Types,
        &[
            (SOAP, "Envelope"),
            (SOAP, "Body"),
            (WSD, "Probe"),
            (WSD, "Types"),
        ],
    ),
    (
        Field::Address,
        &[
            (SOAP, "Envelope"),
            (SOAP, "Body"),
            (WSD, "Resolve"),
            (WSA, "EndpointReference"),
            (WSA, "Address"),
        ],
    ),
];
/// Where a probe names its scopes.
const SCOPES: Path<'_> = &[
    (SOAP, "Envelope"),
    (SOAP, "Body"),
    (WSD, "Probe"),
    (WSD, "Scopes"),
];

impl Request {
    /// Reads the request in `xml`; anything that is not a probe, a resolve
    /// or a metadata request, or is not well-formed, is `None`.
    pub(crate) fn read(xml: &str) -> Option<Self> {
        let mut reader = NsReader::from_str(xml);
        let mut envelope = Envelope::default();
        loop {
            let (namespace, event) = reader.read_resolved_event().ok()?;
            match event {
                Event::Start(start) => envelope.enter(&namespace, start.local_name().as_ref()),
                Event::Empty(empty) => {
                    envelope.enter(&namespace, empty.local_name().as_ref());
                    envelope.leave();
                }
                Event::End(_) => envelope.leave(),
                Event::Text(text) => envelope.add(&text.xml10_content(), reader.resolver()),
                Event::GeneralRef(reference) => {
                    let text = match reference.resolve_char_ref().ok()? {
                        Some(character) => character.to_string(),
                        None => resolve_predefined_entity(&reference.xml10_content())?.to_owned(),
                    };
                    envelope.add(&text, reader.resolver());
                }
                Event::Eof => return envelope.into_request(),
                Event::CData(_)
                | Event::Comment(_)
                | Event::Decl(_)
                | Event::PI(_)
                | Event::DocType(_) => {}
            }
        }
    }
}

/// An envelope as far as it is read: where the reader is, and what it met
/// of a request.
#[derive(Debug, Default)]
struct Envelope {
    /// The namespace and local name of each element down to the reader.
    path: Vec<(String, String)>,
    /// The text of each field met.
    texts: Vec<(Field, String)>,
    /// The types a probe asks for.
    types: Vec<(String, String)>,
    /// Whether a probe names scopes.
    scoped: bool,
}

impl Envelope {
    /// Goes into an element.
    fn enter(&mut self, namespace: &ResolveResult<'_>, name: &str) {
        let namespace = bound(namespace).unwrap_or_default();
        self.path.push((namespace, name.to_owned()));
        self.scoped |= self.is_at(SCOPES);
        if let Some(field) = self.field() {
            self.texts.push((field, String::new()));
        }
    }

    /// Goes back out of the element the reader is in.
    fn leave(&mut self) {
        self.path.pop();
    }

    /// Takes in `text` of the element the reader is in; `resolver` knows the
    /// prefixes there, which a probe's types are written with.
    fn add(&mut self, text: &str, resolver: &NamespaceResolver) {
        match self.field() {
            Some(Field::Types) => {
                let types = text.split_ascii_whitespace().map(QName).filter_map(|name| {
                    let namespace = bound(&resolver.resolve_prefix(name.prefix(), true))?;
                    Some((namespace, name.local_name().as_ref().to_owned()))
                });
                self.types.extend(types);
            }
            Some(Field::Action | Field::MessageId | Field::Address) => {
                if let Some((_, value)) = self.texts.last_mut() {
                    value.push_str(text);
                }
            }
            None => {}
        }
    }

    /// The request the envelope holds, if it is one.
    fn into_request(self) -> Option<Request> {
        let text = |wanted| {
            self.texts
                .iter()
                .find_map(|(field, value)| (*field == wanted).then(|| value.trim().to_owned()))
        };
        let message_id = text(Field::MessageId)?;
        let kind = match text(Field::Action)?.as_str() {
            ACTION_PROBE => Kind::Probe {
                types: self.types,
                scoped: self.scoped,
            },
            ACTION_RESOLVE => Kind::Resolve {
                address: text(Field::Address)?,
            },
            ACTION_GET => Kind::Get,
            _ => return None,
        };
        Some(Request { message_id, kind })
    }

    /// The field whose element the reader is in.
    fn field(&self) -> Option<Field> {
        FIELDS
            .iter()
            .find_map(|&(field, path)| self.is_at(path).then_some(field))
    }

    fn is_at(&self, path: Path<'_>) -> bool {
        self.path
            .iter()
            .map(|(namespace, name)| (namespace.as_str(), name.as_str()))
            .eq(path.iter().copied())
    }
}

/// The namespace a prefix is bound to.
fn bound(namespace: &ResolveResult<'_>) -> Option<String> {
    match namespace {
        ResolveResult::Bound(Namespace(namespace)) => Some((*namespace).to_owned()),
        ResolveResult::Unbound | ResolveResult::Unknown(_) => None,
    }
}

#[cfg(test)]
mod tests {
    use super::{super::WSDP, *};

    /// A probe as Windows 11 sends it.
    const PROBE: &str = r#"<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:wsd="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:wsdp="http://schemas.xmlsoap.org/ws/2006/02/devprof"><soap:Header><wsa:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</wsa:To><wsa:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</wsa:Action><wsa:MessageID>urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc</wsa:MessageID></soap:Header><soap:Body><wsd:Probe><wsd:Types>wsdp:Device</wsd:Types></wsd:Probe></soap:Body></soap:Envelope>"#;

    #[test]
    fn probe_for_a_device_reads_so() {
        let probe = Request::read(PROBE).unwrap();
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
        assert!(!Request::read(&printer).unwrap().matches_the_router());
    }

    #[test]
    fn probe_for_a_computer_matches() {
        let computer = PROBE.replace("wsdp:Device", "pub:Computer").replace(
            "<wsd:Types>",
            "<wsd:Types xmlns:pub=\"http://schemas.microsoft.com/windows/pub/2005/07\">",
        );
        assert!(Request::read(&computer).unwrap().matches_the_router());
    }

    #[test]
    fn probe_for_no_type_matches() {
        let any = PROBE.replace("<wsd:Types>wsdp:Device</wsd:Types>", "");
        assert!(Request::read(&any).unwrap().matches_the_router());
    }

    #[test]
    fn probe_for_a_device_and_a_printer_is_not_for_the_router() {
        let both = PROBE
            .replace("wsdp:Device", "wsdp:Device prn:PrinterServiceType")
            .replace(
                "<wsd:Types>",
                "<wsd:Types xmlns:prn=\"http://schemas.microsoft.com/windows/2006/08/wdp/print\">",
            );
        assert!(!Request::read(&both).unwrap().matches_the_router());
    }

    #[test]
    fn probe_type_reads_by_namespace_not_prefix() {
        let renamed = PROBE
            .replace("wsdp:", "dp:")
            .replace("xmlns:wsdp=", "xmlns:dp=");
        assert!(Request::read(&renamed).unwrap().matches_the_router());
    }

    #[test]
    fn probe_with_scopes_is_not_for_the_router() {
        let scoped = PROBE.replace(
            "</wsd:Types>",
            "</wsd:Types><wsd:Scopes>ldap:///ou=x</wsd:Scopes>",
        );
        assert!(!Request::read(&scoped).unwrap().matches_the_router());
    }

    #[test]
    fn resolve_reads_its_address() {
        let resolve = PROBE.replace("/Probe</wsa:Action>", "/Resolve</wsa:Action>").replace(
            "<wsd:Probe><wsd:Types>wsdp:Device</wsd:Types></wsd:Probe>",
            "<wsd:Resolve><wsa:EndpointReference><wsa:Address>urn:uuid:abc</wsa:Address></wsa:EndpointReference></wsd:Resolve>",
        );
        assert_eq!(
            Request::read(&resolve).unwrap().kind,
            Kind::Resolve {
                address: "urn:uuid:abc".to_owned()
            }
        );
    }

    #[test]
    fn other_action_reads_as_nothing() {
        assert_eq!(
            Request::read(&PROBE.replace("/Probe</wsa:Action>", "/Hello</wsa:Action>")),
            None
        );
    }

    #[test]
    fn malformed_xml_reads_as_nothing() {
        assert_eq!(Request::read("<soap:Envelope><unclosed>"), None);
        assert_eq!(Request::read("not xml"), None);
    }
}
