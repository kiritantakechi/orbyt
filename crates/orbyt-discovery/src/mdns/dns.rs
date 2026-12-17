//! DNS messages (RFC 1035) as mDNS uses them: names read with compression
//! and written without it, the record types DNS-SD needs, and the top bits
//! of a class that mDNS gives meanings (RFC 6762 §5.4 and §10.2).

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
/// The longest a name may be, in wire form.
const MAX_NAME: usize = 255;
/// How many compression pointers one name may follow.
const MAX_POINTERS: usize = 16;

/// Why bytes are not a DNS message.
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub(crate) enum DnsError {
    /// The bytes end inside the message.
    #[error("the message ends early")]
    Truncated,
    /// A name is too long, points forward, or points too often.
    #[error("a name is malformed")]
    Name,
}

/// A domain name: its labels, compared without regard to ASCII case.
#[derive(Debug, Clone, Eq)]
pub(crate) struct Name {
    labels: Vec<Vec<u8>>,
}

impl PartialEq for Name {
    fn eq(&self, other: &Self) -> bool {
        self.labels.len() == other.labels.len()
            && self
                .labels
                .iter()
                .zip(&other.labels)
                .all(|(label, other)| label.eq_ignore_ascii_case(other))
    }
}

impl Name {
    /// The name of `labels`, each of at most 63 bytes.
    pub(crate) fn new<'a>(labels: impl IntoIterator<Item = &'a str>) -> Self {
        Self {
            labels: labels
                .into_iter()
                .map(|label| label.as_bytes().to_vec())
                .collect(),
        }
    }

    /// The name with `label` in front.
    #[must_use]
    pub(crate) fn child(&self, label: &str) -> Self {
        let mut labels = vec![label.as_bytes().to_vec()];
        labels.extend(self.labels.iter().cloned());
        Self { labels }
    }

    fn write(&self, out: &mut Vec<u8>) {
        for label in &self.labels {
            let label = label.get(..63).unwrap_or(label);
            out.push(u8::try_from(label.len()).unwrap_or(63));
            out.extend_from_slice(label);
        }
        out.push(0);
    }
}

impl std::fmt::Display for Name {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.labels
            .iter()
            .try_for_each(|label| write!(formatter, "{}.", String::from_utf8_lossy(label)))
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

    fn write(&self, out: &mut Vec<u8>) {
        match self {
            Self::A(address) => out.extend_from_slice(&address.octets()),
            Self::Aaaa(address) => out.extend_from_slice(&address.octets()),
            Self::Ptr(name) => name.write(out),
            Self::Srv { target, port } => {
                // Priority and weight: one host, no choice to make.
                out.extend_from_slice(&[0, 0, 0, 0]);
                out.extend_from_slice(&port.to_be_bytes());
                target.write(out);
            }
            Self::Txt(strings) => {
                for string in strings {
                    let string = string.get(..255).unwrap_or(string);
                    out.push(u8::try_from(string.len()).unwrap_or(u8::MAX));
                    out.extend_from_slice(string);
                }
            }
            Self::Other(_, bytes) => out.extend_from_slice(bytes),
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

    /// Reads a message from `bytes`. Records not of the Internet class are
    /// skipped.
    ///
    /// # Errors
    ///
    /// When `bytes` are not a message.
    pub(crate) fn read(bytes: &[u8]) -> Result<Self, DnsError> {
        let mut reader = Reader { bytes, at: 0 };
        let id = reader.u16()?;
        let flags = reader.u16()?;
        let counts = [reader.u16()?, reader.u16()?, reader.u16()?, reader.u16()?];
        let [questions, answers, authorities, additionals] = counts;
        let questions = (0..questions)
            .map(|_| reader.question())
            .collect::<Result<Vec<_>, _>>()?;
        let mut section = |count: u16| -> Result<Vec<Record>, DnsError> {
            (0..count)
                .map(|_| reader.record())
                .filter_map(Result::transpose)
                .collect()
        };
        let answers = section(answers)?;
        let authorities = section(authorities)?;
        let additionals = section(additionals)?;
        Ok(Self {
            id,
            flags,
            questions: questions.into_iter().flatten().collect(),
            answers,
            authorities,
            additionals,
        })
    }

    /// The message in wire form, its names uncompressed.
    pub(crate) fn write(&self) -> Vec<u8> {
        let count = |len: usize| u16::try_from(len).unwrap_or(u16::MAX);
        let mut out = Vec::with_capacity(512);
        out.extend_from_slice(&self.id.to_be_bytes());
        out.extend_from_slice(&self.flags.to_be_bytes());
        for len in [
            self.questions.len(),
            self.answers.len(),
            self.authorities.len(),
            self.additionals.len(),
        ] {
            out.extend_from_slice(&count(len).to_be_bytes());
        }
        for question in &self.questions {
            question.name.write(&mut out);
            out.extend_from_slice(&question.kind.to_be_bytes());
            let class = if question.unicast {
                CLASS_IN | TOP_BIT
            } else {
                CLASS_IN
            };
            out.extend_from_slice(&class.to_be_bytes());
        }
        for record in self
            .answers
            .iter()
            .chain(&self.authorities)
            .chain(&self.additionals)
        {
            record.name.write(&mut out);
            out.extend_from_slice(&record.data.kind().to_be_bytes());
            let class = if record.flush {
                CLASS_IN | TOP_BIT
            } else {
                CLASS_IN
            };
            out.extend_from_slice(&class.to_be_bytes());
            out.extend_from_slice(&record.ttl.to_be_bytes());
            let mut data = Vec::new();
            record.data.write(&mut data);
            out.extend_from_slice(&count(data.len()).to_be_bytes());
            out.extend_from_slice(&data);
        }
        out
    }
}

struct Reader<'a> {
    bytes: &'a [u8],
    at: usize,
}

impl Reader<'_> {
    fn take<const N: usize>(&mut self) -> Result<[u8; N], DnsError> {
        let taken = self
            .bytes
            .get(self.at..)
            .and_then(<[u8]>::first_chunk::<N>)
            .copied()
            .ok_or(DnsError::Truncated)?;
        self.at += N;
        Ok(taken)
    }

    fn u16(&mut self) -> Result<u16, DnsError> {
        self.take().map(u16::from_be_bytes)
    }

    fn u32(&mut self) -> Result<u32, DnsError> {
        self.take().map(u32::from_be_bytes)
    }

    fn name(&mut self) -> Result<Name, DnsError> {
        let (name, end) = read_name(self.bytes, self.at)?;
        self.at = end;
        Ok(name)
    }

    /// A question; `None` when it is not of the Internet class.
    fn question(&mut self) -> Result<Option<Question>, DnsError> {
        let name = self.name()?;
        let kind = self.u16()?;
        let class = self.u16()?;
        Ok((class & !TOP_BIT == CLASS_IN).then_some(Question {
            name,
            kind,
            unicast: class & TOP_BIT != 0,
        }))
    }

    /// A record; `None` when it is not of the Internet class.
    fn record(&mut self) -> Result<Option<Record>, DnsError> {
        let name = self.name()?;
        let kind = self.u16()?;
        let class = self.u16()?;
        let ttl = self.u32()?;
        let len = usize::from(self.u16()?);
        let start = self.at;
        let end = start + len;
        let bytes = self.bytes.get(start..end).ok_or(DnsError::Truncated)?;
        self.at = end;
        if class & !TOP_BIT != CLASS_IN {
            return Ok(None);
        }
        let data = match kind {
            kind::A => Data::A(Ipv4Addr::from(
                *bytes.first_chunk::<4>().ok_or(DnsError::Truncated)?,
            )),
            kind::AAAA => Data::Aaaa(Ipv6Addr::from(
                *bytes.first_chunk::<16>().ok_or(DnsError::Truncated)?,
            )),
            kind::PTR => Data::Ptr(read_name(self.bytes, start)?.0),
            kind::SRV => {
                let port = bytes
                    .get(4..6)
                    .and_then(|port| port.first_chunk::<2>())
                    .ok_or(DnsError::Truncated)?;
                Data::Srv {
                    target: read_name(self.bytes, start + 6)?.0,
                    port: u16::from_be_bytes(*port),
                }
            }
            kind::TXT => Data::Txt(read_strings(bytes)?),
            other => Data::Other(other, bytes.to_vec()),
        };
        Ok(Some(Record {
            name,
            flush: class & TOP_BIT != 0,
            ttl,
            data,
        }))
    }
}

/// Reads the name at `at` of `message`: the name, and where the bytes after
/// it start. A pointer must point back, and only [`MAX_POINTERS`] times.
fn read_name(message: &[u8], at: usize) -> Result<(Name, usize), DnsError> {
    let mut labels = Vec::new();
    let mut position = at;
    let mut end = None;
    let mut pointers = 0;
    let mut length = 1;
    loop {
        let len = *message.get(position).ok_or(DnsError::Truncated)?;
        match len {
            0 => break,
            1..=63 => {
                let label = message
                    .get(position + 1..position + 1 + usize::from(len))
                    .ok_or(DnsError::Truncated)?;
                length += 1 + label.len();
                if length > MAX_NAME {
                    return Err(DnsError::Name);
                }
                labels.push(label.to_vec());
                position += 1 + label.len();
            }
            0xc0..=0xff => {
                let low = *message.get(position + 1).ok_or(DnsError::Truncated)?;
                let target = usize::from(u16::from_be_bytes([len & 0x3f, low]));
                pointers += 1;
                if target >= position || pointers > MAX_POINTERS {
                    return Err(DnsError::Name);
                }
                end.get_or_insert(position + 2);
                position = target;
            }
            64..=0xbf => return Err(DnsError::Name),
        }
    }
    Ok((Name { labels }, end.unwrap_or(position + 1)))
}

fn read_strings(mut bytes: &[u8]) -> Result<Vec<Vec<u8>>, DnsError> {
    let mut strings = Vec::new();
    while let Some((&len, rest)) = bytes.split_first() {
        let (string, rest) = rest
            .split_at_checked(usize::from(len))
            .ok_or(DnsError::Truncated)?;
        strings.push(string.to_vec());
        bytes = rest;
    }
    Ok(strings)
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
                record(&service, Data::Ptr(service.child("Orbyt"))),
                record(&host, Data::A(Ipv4Addr::new(10, 0, 0, 1))),
                record(&host, Data::Aaaa("fd00::1".parse().unwrap())),
            ],
            authorities: vec![record(
                &service.child("Orbyt"),
                Data::Srv {
                    target: host.clone(),
                    port: 445,
                },
            )],
            additionals: vec![
                record(&service.child("Orbyt"), Data::Txt(vec![b"a=b".to_vec()])),
                record(&service.child("Empty"), Data::Txt(vec![Vec::new()])),
            ],
        };
        assert_eq!(Message::read(&message.write()).unwrap(), message);
    }

    #[test]
    fn empty_text_record_is_one_empty_string() {
        let mut out = Vec::new();
        Data::Txt(vec![Vec::new()]).write(&mut out);
        assert_eq!(out, [0]);
        assert_eq!(read_strings(&out).unwrap(), [Vec::<u8>::new()]);
    }

    #[test]
    fn names_compare_without_case() {
        assert_eq!(Name::new(["Orbyt", "LOCAL"]), Name::new(["orbyt", "local"]));
        assert_ne!(Name::new(["orbyt"]), Name::new(["orbyt", "local"]));
    }

    #[test]
    fn compressed_name_reads_through_its_pointer() {
        // "local" at 0, then "orbyt" + pointer to 0 at 7.
        let bytes = [
            5, b'l', b'o', b'c', b'a', b'l', 0, 5, b'o', b'r', b'b', b'y', b't', 0xc0, 0,
        ];
        let (name, end) = read_name(&bytes, 7).unwrap();
        assert_eq!(name, Name::new(["orbyt", "local"]));
        assert_eq!(end, 15);
    }

    #[test]
    fn pointer_loop_is_refused() {
        let bytes = [0xc0, 0];
        assert_eq!(read_name(&bytes, 0), Err(DnsError::Name));
        let forward = [0xc0, 2, 0];
        assert_eq!(read_name(&forward, 0), Err(DnsError::Name));
    }

    #[test]
    fn truncated_message_is_refused() {
        assert_eq!(Message::read(&[0, 0, 0]), Err(DnsError::Truncated));
        let one_question = [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 3, b'a'];
        assert_eq!(Message::read(&one_question), Err(DnsError::Truncated));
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
