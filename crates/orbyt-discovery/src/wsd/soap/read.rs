//! Namespace-aware streaming XML parser for incoming WS-Discovery and
//! WS-Transfer SOAP 1.2 requests.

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

/// Extracted SOAP header or body text element.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Field {
    Action,
    MessageId,
    Types,
    Scopes,
    Address,
}

/// Exact ancestor path of `(namespace_uri, local_name)` pairs from the root.
type Path<'a> = &'a [(&'a str, &'a str)];

/// Element paths recognized inside a SOAP 1.2 envelope.
const FIELDS: [(Field, Path<'_>); 5] = [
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
        Field::Scopes,
        &[
            (SOAP, "Envelope"),
            (SOAP, "Body"),
            (WSD, "Probe"),
            (WSD, "Scopes"),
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

impl Request {
    /// Parses a WS-Discovery `Probe`, `Resolve`, or WS-Transfer `Get` request
    /// from `xml`, returning `None` on malformed XML, unbound or malformed
    /// `<wsd:Types>` `QName`s, unrecognized actions, or missing/empty required
    /// WS-Addressing fields.
    pub(crate) fn read(xml: &str) -> Option<Self> {
        let mut reader = NsReader::from_str(xml);
        let mut envelope = Envelope::default();
        loop {
            let (namespace, event) = reader.read_resolved_event().ok()?;
            match event {
                Event::Start(start) => envelope.enter(&namespace, start.local_name().as_ref())?,
                Event::Empty(empty) => {
                    envelope.enter(&namespace, empty.local_name().as_ref())?;
                    envelope.leave(reader.resolver())?;
                }
                Event::End(_) => envelope.leave(reader.resolver())?,
                Event::Text(text) => envelope.add(&text.xml10_content()),
                Event::CData(cdata) => envelope.add(&cdata.xml10_content()),
                Event::GeneralRef(reference) => {
                    let text = match reference.resolve_char_ref().ok()? {
                        Some(character) => character.to_string(),
                        None => resolve_predefined_entity(&reference.xml10_content())?.to_owned(),
                    };
                    envelope.add(&text);
                }
                Event::Eof => return envelope.into_request(),
                Event::Comment(_) | Event::Decl(_) | Event::PI(_) | Event::DocType(_) => {}
            }
        }
    }
}

/// Accumulator tracking XML element path and extracted SOAP field values.
#[derive(Debug, Default)]
struct Envelope {
    path: Vec<(String, String)>,
    texts: Vec<(Field, String)>,
    types: Option<Vec<(String, String)>>,
    scoped: bool,
}

impl Envelope {
    fn enter(&mut self, namespace: &ResolveResult<'_>, name: &str) -> Option<()> {
        if self.field() == Some(Field::Types) {
            return None;
        }
        let namespace = bound(namespace).unwrap_or_default();
        self.path.push((namespace, name.to_owned()));
        if let Some(field) = self.field() {
            if field == Field::Types && self.types.is_some() {
                return None;
            }
            self.texts.push((field, String::new()));
        }
        Some(())
    }

    fn leave(&mut self, resolver: &NamespaceResolver) -> Option<()> {
        if self.field() == Some(Field::Types) {
            let raw = self
                .texts
                .last()
                .filter(|(field, _)| *field == Field::Types)
                .map_or("", |(_, value)| value.as_str());
            let types = raw
                .split_ascii_whitespace()
                .map(|token| resolve_qname(token, resolver))
                .collect::<Option<Vec<_>>>()?;
            self.types = Some(types);
        }
        self.path.pop();
        Some(())
    }

    fn add(&mut self, text: &str) {
        match self.field() {
            Some(Field::Scopes) => {
                self.scoped |= text.split_ascii_whitespace().next().is_some();
            }
            Some(Field::Action | Field::MessageId | Field::Types | Field::Address) => {
                if let Some((_, value)) = self.texts.last_mut() {
                    value.push_str(text);
                }
            }
            None => {}
        }
    }

    fn into_request(self) -> Option<Request> {
        let text = |wanted| {
            self.texts
                .iter()
                .find_map(|(field, value)| (*field == wanted).then(|| value.trim().to_owned()))
                .filter(|value| !value.is_empty())
        };
        let message_id = text(Field::MessageId)?;
        let kind = match text(Field::Action)?.as_str() {
            ACTION_PROBE => Kind::Probe {
                types: self.types.unwrap_or_default(),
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

fn resolve_qname(token: &str, resolver: &NamespaceResolver) -> Option<(String, String)> {
    if let Some((prefix, local)) = token.split_once(':') {
        if prefix.is_empty() || local.is_empty() || local.contains(':') {
            return None;
        }
    } else if token.is_empty() {
        return None;
    }
    let name = QName(token);
    let namespace = bound(&resolver.resolve_prefix(name.prefix(), true))
        .filter(|namespace| !namespace.is_empty())?;
    Some((namespace, name.local_name().as_ref().to_owned()))
}

fn bound(namespace: &ResolveResult<'_>) -> Option<String> {
    match namespace {
        ResolveResult::Bound(Namespace(namespace)) => Some((*namespace).to_owned()),
        ResolveResult::Unbound | ResolveResult::Unknown(_) => None,
    }
}

#[cfg(test)]
mod tests {
    use super::{super::WSDP, *};

    /// Representative WS-Discovery Probe sent by Windows 11.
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
    fn probe_with_scopes_is_not_for_the_router_while_empty_scopes_matches() {
        let scoped = PROBE.replace(
            "</wsd:Types>",
            "</wsd:Types><wsd:Scopes>ldap:///ou=x</wsd:Scopes>",
        );
        assert!(!Request::read(&scoped).unwrap().matches_the_router());

        let empty_scopes = PROBE.replace("</wsd:Types>", "</wsd:Types><wsd:Scopes/>");
        assert!(Request::read(&empty_scopes).unwrap().matches_the_router());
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
    fn empty_message_id_or_empty_resolve_address_is_refused() {
        let empty_id = PROBE.replace("urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc", "   ");
        assert_eq!(Request::read(&empty_id), None);

        let empty_address = PROBE
            .replace("/Probe</wsa:Action>", "/Resolve</wsa:Action>")
            .replace(
                "<wsd:Probe><wsd:Types>wsdp:Device</wsd:Types></wsd:Probe>",
                "<wsd:Resolve><wsa:EndpointReference><wsa:Address/></wsa:EndpointReference></wsd:Resolve>",
            );
        assert_eq!(Request::read(&empty_address), None);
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

    #[test]
    fn unbound_or_malformed_probe_types_are_refused() {
        for bad_types in [
            "foo:Printer",
            "wsdp:Device foo:Printer",
            "wsdp:",
            ":Device",
            "wsdp:Device:Extra",
            "Device",
        ] {
            let xml = PROBE.replace("wsdp:Device", bad_types);
            assert_eq!(Request::read(&xml), None, "{bad_types}");
        }

        let duplicate = PROBE.replace(
            "<wsd:Types>wsdp:Device</wsd:Types>",
            "<wsd:Types>wsdp:Device</wsd:Types><wsd:Types>wsdp:Device</wsd:Types>",
        );
        assert_eq!(Request::read(&duplicate), None);

        let nested = PROBE.replace("wsdp:Device", "wsdp:<wsd:Child/>Device");
        assert_eq!(Request::read(&nested), None);
    }

    #[test]
    fn entity_split_and_element_scoped_probe_types_read_so() {
        let entity_split = PROBE.replace("wsdp:Device", "wsdp:&#x44;evice");
        let parsed = Request::read(&entity_split).unwrap();
        assert_eq!(
            parsed.kind,
            Kind::Probe {
                types: vec![(WSDP.to_owned(), "Device".to_owned())],
                scoped: false,
            }
        );
        assert!(parsed.matches_the_router());

        let on_types = PROBE
            .replace(
                " xmlns:wsdp=\"http://schemas.xmlsoap.org/ws/2006/02/devprof\"",
                "",
            )
            .replace(
                "<wsd:Types>",
                "<wsd:Types xmlns:wsdp=\"http://schemas.xmlsoap.org/ws/2006/02/devprof\">",
            );
        let parsed = Request::read(&on_types).unwrap();
        assert_eq!(
            parsed.kind,
            Kind::Probe {
                types: vec![(WSDP.to_owned(), "Device".to_owned())],
                scoped: false,
            }
        );
        assert!(parsed.matches_the_router());

        let default_on_types = PROBE.replace("wsdp:Device", "Device").replace(
            "<wsd:Types>",
            "<wsd:Types xmlns=\"http://schemas.xmlsoap.org/ws/2006/02/devprof\">",
        );
        assert!(
            Request::read(&default_on_types)
                .unwrap()
                .matches_the_router()
        );
    }
}
