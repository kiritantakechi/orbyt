//! DNS message representation for mDNS/DNS-SD (RFC 1035 and RFC 6762).

mod read;
mod write;

use std::net::{Ipv4Addr, Ipv6Addr};

/// DNS resource record type codes used by DNS-SD.
pub(crate) mod kind {
    pub(crate) const A: u16 = 1;
    pub(crate) const PTR: u16 = 12;
    pub(crate) const TXT: u16 = 16;
    pub(crate) const AAAA: u16 = 28;
    pub(crate) const SRV: u16 = 33;
    pub(crate) const ANY: u16 = 255;
}

/// DNS Internet class (`IN`).
const CLASS_IN: u16 = 1;
/// Top bit of the class field: `QU` (unicast response desired) in questions,
/// and `cache-flush` in resource records (RFC 6762 §5.4, §10.2).
const TOP_BIT: u16 = 0x8000;
/// Header flags for an authoritative mDNS response (`QR | AA`).
pub(crate) const RESPONSE: u16 = 0x8400;
/// `QR` flag bit distinguishing responses from queries.
const QR: u16 = 0x8000;
/// Mask of `OPCODE` (`0x7800`) and `RCODE` (`0x000f`), both required to be zero
/// in valid mDNS packets (RFC 6762 §18.3, §18.11).
const NON_STANDARD_MASK: u16 = 0x780f;

/// Single DNS label (up to 63 octets), compared case-insensitively for ASCII.
#[derive(Debug, Clone, Eq)]
pub(crate) struct Label(Vec<u8>);

impl PartialEq for Label {
    fn eq(&self, other: &Self) -> bool {
        self.0.eq_ignore_ascii_case(&other.0)
    }
}

impl Label {
    /// Maximum wire length of a single DNS label in octets.
    const MAX: usize = 63;

    /// Constructs a label of `text` followed by `suffix`, truncating `text` on
    /// a UTF-8 character boundary so the combined length never exceeds 63 bytes.
    pub(crate) fn new(text: &str, suffix: &str) -> Self {
        let suffix = suffix.bytes().take(Self::MAX);
        let (text, _) = text.split_at(text.floor_char_boundary(Self::MAX - suffix.len()));
        Self(text.bytes().chain(suffix).collect())
    }
}

/// Sequence of DNS labels forming a domain name.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Name {
    labels: Vec<Label>,
}

impl Name {
    /// Builds a domain name from an iterator of label strings.
    pub(crate) fn new<'a>(labels: impl IntoIterator<Item = &'a str>) -> Self {
        Self {
            labels: labels
                .into_iter()
                .map(|label| Label::new(label, ""))
                .collect(),
        }
    }

    /// Prepends `label` as a child subdomain of `self`.
    #[must_use]
    pub(crate) fn child(&self, label: Label) -> Self {
        Self {
            labels: [label]
                .into_iter()
                .chain(self.labels.iter().cloned())
                .collect(),
        }
    }
}

impl std::fmt::Display for Name {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.labels
            .iter()
            .try_for_each(|Label(label)| write!(formatter, "{}.", String::from_utf8_lossy(label)))
    }
}

/// DNS question entry.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Question {
    pub(crate) name: Name,
    /// Record type code, or [`kind::ANY`].
    pub(crate) kind: u16,
    /// `true` when the `QU` bit requests a unicast response.
    pub(crate) unicast: bool,
}

/// Parsed resource record payload.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum Data {
    /// IPv4 address (`A`).
    A(Ipv4Addr),
    /// IPv6 address (`AAAA`).
    Aaaa(Ipv6Addr),
    /// Target domain name (`PTR`).
    Ptr(Name),
    /// Service location (`SRV`).
    Srv {
        priority: u16,
        weight: u16,
        port: u16,
        target: Name,
    },
    /// Length-prefixed character strings (`TXT`; RFC 6763 §6.1).
    Txt(Vec<Vec<u8>>),
    /// Unrecognized record type and raw RDATA bytes.
    Other(u16, Vec<u8>),
}

impl Data {
    /// Returns the DNS wire type code for this payload.
    pub(crate) fn kind(&self) -> u16 {
        match self {
            Self::A(_) => kind::A,
            Self::Aaaa(_) => kind::AAAA,
            Self::Ptr(_) => kind::PTR,
            Self::Srv { .. } => kind::SRV,
            Self::Txt(_) => kind::TXT,
            Self::Other(kind, _) => *kind,
        }
    }
}

/// DNS resource record.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Record {
    pub(crate) name: Name,
    /// `true` when the mDNS `cache-flush` bit is set.
    pub(crate) flush: bool,
    /// Cache lifetime in seconds (`0` indicates a goodbye record).
    pub(crate) ttl: u32,
    pub(crate) data: Data,
}

/// Parsed DNS packet.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub(crate) struct Message {
    /// Transaction ID (zero in multicast mDNS; echoed in legacy unicast replies).
    pub(crate) id: u16,
    pub(crate) flags: u16,
    pub(crate) questions: Vec<Question>,
    pub(crate) answers: Vec<Record>,
    pub(crate) authorities: Vec<Record>,
    pub(crate) additionals: Vec<Record>,
}

impl Message {
    /// Returns `true` when the `QR` bit marks the packet as a response.
    pub(crate) fn is_response(&self) -> bool {
        self.flags & QR != 0
    }

    /// Returns `true` for a query that proposes records of its own, as only a
    /// probe does (RFC 6762 §8.1).
    pub(crate) fn is_probe(&self) -> bool {
        !self.is_response() && !self.authorities.is_empty()
    }

    /// Returns `true` when `OPCODE` and `RCODE` are both zero as required by
    /// RFC 6762 §18.3 and §18.11.
    pub(crate) fn is_standard(&self) -> bool {
        self.flags & NON_STANDARD_MASK == 0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn record(name: &Name, data: Data) -> Record {
        Record {
            name: name.clone(),
            flush: true,
            ttl: 120,
            data,
        }
    }

    #[test]
    fn message_round_trips() {
        let host = Name::new(["orbyt", "local"]);
        let service = Name::new(["_smb", "_tcp", "local"]);
        let message = Message {
            id: 7,
            flags: RESPONSE,
            questions: vec![Question {
                name: service.clone(),
                kind: kind::PTR,
                unicast: true,
            }],
            answers: vec![
                record(&service, Data::Ptr(service.child(Label::new("Orbyt", "")))),
                record(&host, Data::A(Ipv4Addr::new(10, 0, 0, 1))),
                record(&host, Data::Aaaa("fd00::1".parse().unwrap())),
            ],
            authorities: vec![record(
                &service.child(Label::new("Orbyt", "")),
                Data::Srv {
                    priority: 10,
                    weight: 20,
                    port: 445,
                    target: host.clone(),
                },
            )],
            additionals: vec![
                record(
                    &service.child(Label::new("Orbyt", "")),
                    Data::Txt(vec![b"a=b".to_vec()]),
                ),
                record(
                    &service.child(Label::new("Empty", "")),
                    Data::Txt(vec![Vec::new()]),
                ),
            ],
        };
        assert_eq!(Message::read(&message.write()).unwrap(), message);
    }

    #[test]
    fn a_label_is_cut_before_its_suffix() {
        let label = |text: &str, suffix| Label::new(text, suffix).0;
        assert_eq!(label("orbyt", " (2)"), b"orbyt (2)");
        let long = "a".repeat(63);
        assert_eq!(label(&long, ""), long.as_bytes());
        assert_eq!(
            label(&long, "-2"),
            format!("{}-2", "a".repeat(61)).as_bytes()
        );
        // Truncates cleanly on multi-byte UTF-8 character boundaries (`é` is 2 bytes).
        assert_eq!(label(&"é".repeat(32), ""), "é".repeat(31).as_bytes());
    }

    #[test]
    fn names_compare_without_case() {
        assert_eq!(Name::new(["Orbyt", "LOCAL"]), Name::new(["orbyt", "local"]));
        assert_ne!(Name::new(["orbyt"]), Name::new(["orbyt", "local"]));
    }

    #[test]
    fn question_s_top_bit_asks_for_unicast() {
        let message = Message {
            questions: vec![Question {
                name: Name::new(["x", "local"]),
                kind: kind::ANY,
                unicast: true,
            }],
            ..Message::default()
        };
        let bytes = message.write();
        assert_eq!(bytes.get(bytes.len() - 2..), Some(&[0x80, 1][..]));
        assert!(
            Message::read(&bytes)
                .unwrap()
                .questions
                .first()
                .unwrap()
                .unicast
        );
    }
}
