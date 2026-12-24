//! Reading a message: names with their compression, and the records of the
//! types the responder knows.

use std::net::{Ipv4Addr, Ipv6Addr};

use super::{CLASS_IN, Data, Label, Message, Name, Question, Record, TOP_BIT, kind};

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

impl Message {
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
}

/// A message, and how far it is read.
#[derive(Debug)]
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
                labels.push(Label(label.to_vec()));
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

/// Reads the strings of a TXT record, each after its length.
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
}
