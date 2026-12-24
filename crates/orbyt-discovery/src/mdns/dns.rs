//! DNS messages (RFC 1035) as mDNS uses them: the record types DNS-SD
//! needs, and the top bits of a class that mDNS gives meanings (RFC 6762
//! §5.4 and §10.2).

mod read;
mod write;

use std::net::{Ipv4Addr, Ipv6Addr};

/// Record types.
pub(crate) mod kind {
    pub(crate) const A: u16 = 1;
    pub(crate) const PTR: u16 = 12;
    pub(crate) const TXT: u16 = 16;
    pub(crate) const AAAA: u16 = 28;
    pub(crate) const SRV: u16 = 33;
    pub(crate) const ANY: u16 = 255;
}

/// The Internet class.
const CLASS_IN: u16 = 1;
/// The top bit of a question's class: a unicast answer is wanted. Of a
/// record's: the record replaces those of its name and type.
const TOP_BIT: u16 = 0x8000;
/// The header's flags of a response: QR and AA.
pub(crate) const RESPONSE: u16 = 0x8400;
/// The QR bit.
const QR: u16 = 0x8000;

/// A label of a name: at most 63 bytes, compared without regard to ASCII
/// case.
#[derive(Debug, Clone, Eq)]
pub(crate) struct Label(Vec<u8>);

impl PartialEq for Label {
    fn eq(&self, other: &Self) -> bool {
        self.0.eq_ignore_ascii_case(&other.0)
    }
}

impl Label {
    /// The most bytes a label holds.
    const MAX: usize = 63;

    /// `text` with `suffix` after it, `text` cut short by what a label does
    /// not hold of the two.
    pub(crate) fn new(text: &str, suffix: &str) -> Self {
        let suffix = suffix.bytes().take(Self::MAX);
        let (text, _) = text.split_at(text.floor_char_boundary(Self::MAX - suffix.len()));
        Self(text.bytes().chain(suffix).collect())
    }
}

/// A domain name: its labels.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Name {
    labels: Vec<Label>,
}

impl Name {
    /// The name of `labels`.
    pub(crate) fn new<'a>(labels: impl IntoIterator<Item = &'a str>) -> Self {
        Self {
            labels: labels
                .into_iter()
                .map(|label| Label::new(label, ""))
                .collect(),
        }
    }

    /// The name with `label` in front.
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

/// A question.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Question {
    /// The name asked about.
    pub(crate) name: Name,
    /// The type asked for, or [`kind::ANY`].
    pub(crate) kind: u16,
    /// Whether the asker wants the answer unicast (the QU bit).
    pub(crate) unicast: bool,
}

/// What a record holds.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum Data {
    /// An IPv4 address.
    A(Ipv4Addr),
    /// An IPv6 address.
    Aaaa(Ipv6Addr),
    /// A name pointed to.
    Ptr(Name),
    /// A service's host and port.
    Srv {
        /// The host.
        target: Name,
        /// The port.
        port: u16,
    },
    /// Text strings, as the record holds them: an empty record is one empty
    /// string (RFC 6763 §6.1).
    Txt(Vec<Vec<u8>>),
    /// A type this responder does not read: its type and bytes.
    Other(u16, Vec<u8>),
}

impl Data {
    /// The record type of the data.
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

/// A resource record.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Record {
    /// Its name.
    pub(crate) name: Name,
    /// Whether it replaces the other records of its name and type (the
    /// cache-flush bit).
    pub(crate) flush: bool,
    /// How long it may be kept, in seconds; 0 says goodbye.
    pub(crate) ttl: u32,
    /// What it holds.
    pub(crate) data: Data,
}

/// A DNS message.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub(crate) struct Message {
    /// The id, which a legacy unicast answer echoes.
    pub(crate) id: u16,
    /// The header's flags.
    pub(crate) flags: u16,
    /// Its questions.
    pub(crate) questions: Vec<Question>,
    /// Its answers, or a query's known answers.
    pub(crate) answers: Vec<Record>,
    /// Its authority records, or a probe's proposed records.
    pub(crate) authorities: Vec<Record>,
    /// Its additional records.
    pub(crate) additionals: Vec<Record>,
}

impl Message {
    /// Whether the message is a response.
    pub(crate) fn is_response(&self) -> bool {
        self.flags & QR != 0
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
                    target: host.clone(),
                    port: 445,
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
        // Between two characters: é is two bytes.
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
