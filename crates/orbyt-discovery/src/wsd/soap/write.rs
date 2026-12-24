//! Writing the messages the router sends as a target service.

use std::fmt::Write as _;

use quick_xml::escape::escape;

use super::{Endpoint, PUB, Request, SOAP, Sequence, TYPES, WSA, WSD, WSDP};

/// WS-MetadataExchange.
const WSX: &str = "http://schemas.xmlsoap.org/ws/2004/09/mex";
/// Microsoft's PnP-X.
const PNPX: &str = "http://schemas.microsoft.com/windows/pnpx/2005/10";

/// Where a message to every target service goes.
const TO_DISCOVERY: &str = "urn:schemas-xmlsoap-org:ws:2005:04:discovery";
/// Where a reply goes: back to whoever sent the request.
const TO_ANONYMOUS: &str = "http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous";

const ACTION_HELLO: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Hello";
const ACTION_BYE: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/Bye";
const ACTION_PROBE_MATCHES: &str = "http://schemas.xmlsoap.org/ws/2005/04/discovery/ProbeMatches";
const ACTION_RESOLVE_MATCHES: &str =
    "http://schemas.xmlsoap.org/ws/2005/04/discovery/ResolveMatches";
const ACTION_GET_RESPONSE: &str = "http://schemas.xmlsoap.org/ws/2004/09/transfer/GetResponse";

impl Endpoint {
    /// The Hello the router multicasts when it starts.
    pub(crate) fn hello(&self, xaddrs: &str, message_id: &str, sequence: &Sequence) -> String {
        let header = Header {
            to: TO_DISCOVERY,
            action: ACTION_HELLO,
            message_id,
            relates_to: None,
            sequence: Some(sequence),
        };
        envelope(
            header,
            &format!("<wsd:Hello>{}</wsd:Hello>", self.description(Some(xaddrs))),
        )
    }

    /// The Bye the router multicasts when it stops.
    pub(crate) fn bye(&self, message_id: &str, sequence: &Sequence) -> String {
        let header = Header {
            to: TO_DISCOVERY,
            action: ACTION_BYE,
            message_id,
            relates_to: None,
            sequence: Some(sequence),
        };
        envelope(header, &format!("<wsd:Bye>{}</wsd:Bye>", self.reference()))
    }

    /// The router's answer to `probe`.
    pub(crate) fn probe_matches(
        &self,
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
            self.description(None)
        );
        envelope(header, &body)
    }

    /// The router's answer to `resolve`.
    pub(crate) fn resolve_matches(
        &self,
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
            self.description(Some(xaddrs))
        );
        envelope(header, &body)
    }

    /// The router's metadata, which Windows reads for the name and workgroup
    /// it shows: the answer to `get`.
    pub(crate) fn get_response(&self, get: &Request, message_id: &str) -> String {
        let header = Header {
            to: TO_ANONYMOUS,
            action: ACTION_GET_RESPONSE,
            message_id,
            relates_to: Some(&get.message_id),
            sequence: None,
        };
        let host = escape(self.host.as_str());
        let uuid = escape(&self.uuid);
        let workgroup = escape(self.workgroup.as_str());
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
            self.reference()
        );
        envelope(header, &body)
    }

    /// The endpoint's address, as a message refers to it.
    fn reference(&self) -> String {
        format!(
            "<wsa:EndpointReference><wsa:Address>urn:uuid:{}</wsa:Address></wsa:EndpointReference>",
            escape(&self.uuid)
        )
    }

    /// The endpoint's reference, types, addresses and metadata version, which
    /// Hello, ProbeMatch and ResolveMatch share.
    fn description(&self, xaddrs: Option<&str>) -> String {
        let xaddrs = xaddrs.map_or_else(String::new, |xaddrs| {
            format!("<wsd:XAddrs>{}</wsd:XAddrs>", escape(xaddrs))
        });
        format!(
            "{}<wsd:Types>{TYPES}</wsd:Types>{xaddrs}<wsd:MetadataVersion>1</wsd:MetadataVersion>",
            self.reference()
        )
    }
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

/// A message: its header, and `body` in its body.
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

#[cfg(test)]
mod tests {
    use quick_xml::{Reader, events::Event};

    use super::{super::Kind, *};
    use crate::host::{HostName, Workgroup};

    fn endpoint() -> Endpoint {
        Endpoint {
            uuid: "12345678-1234-8234-9234-123456789abc".to_owned(),
            host: HostName::try_from("Orbyt".to_owned()).unwrap(),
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

    fn request(kind: Kind) -> Request {
        Request {
            message_id: "urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc".to_owned(),
            kind,
        }
    }

    #[test]
    fn messages_are_well_formed() {
        let probe = request(Kind::Probe {
            types: Vec::new(),
            scoped: false,
        });
        let resolve = request(Kind::Resolve {
            address: "urn:uuid:abc".to_owned(),
        });
        let xaddrs = "http://10.0.0.1:5357/x";
        let messages = [
            endpoint().hello(xaddrs, "m1", &sequence()),
            endpoint().bye("m2", &sequence()),
            endpoint().probe_matches(&probe, "m3", &sequence()),
            endpoint().resolve_matches(&resolve, xaddrs, "m4", &sequence()),
            endpoint().get_response(&request(Kind::Get), "m5"),
        ];
        for message in messages {
            let mut reader = Reader::from_str(&message);
            while !matches!(reader.read_event().unwrap(), Event::Eof) {}
        }
    }

    #[test]
    fn metadata_names_the_computer_and_its_workgroup() {
        let metadata = endpoint().get_response(&request(Kind::Get), "m5");
        assert!(metadata.contains("<pub:Computer>Orbyt/Workgroup:HOME_LAN</pub:Computer>"));
        assert!(metadata.contains(
            "<wsa:RelatesTo>urn:uuid:0e8a3d5c-1111-4c4c-9a9a-123456789abc</wsa:RelatesTo>"
        ));
    }
}
