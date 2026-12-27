//! DNS wire-format parser with pointer-loop and RDATA bounds validation.

use std::net::{Ipv4Addr, Ipv6Addr};

use super::{CLASS_IN, Data, Label, Message, Name, Question, Record, TOP_BIT, kind};

/// Maximum uncompressed wire length of a DNS domain name (RFC 1035 §2.3.4).
const MAX_NAME: usize = 255;
/// Maximum number of compression pointers followed while decoding a single name.
const MAX_POINTERS: usize = 16;

/// Wire-format decoding failure for an incoming DNS packet.
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub(crate) enum DnsError {
    /// Packet or RDATA ended prematurely.
    #[error("the message ends early")]
    Truncated,
    /// Domain name exceeded 255 octets, used reserved label bits, pointed
    /// forward, or exceeded [`MAX_POINTERS`].
    #[error("a name is malformed")]
    Name,
    /// Resource record RDATA length did not match its record type's wire layout.
    #[error("a resource record payload is malformed")]
    Record,
}

impl Message {
    /// Decodes a DNS message from `bytes`, skipping questions and records
    /// outside the Internet (`IN`) class.
    ///
    /// # Errors
    ///
    /// Returns [`DnsError`] if the header, names, or record payloads are
    /// truncated or malformed.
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

/// Cursor over a DNS packet slice.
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

    /// Reads one question, returning `None` if its class is not `IN`.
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

    /// Reads one resource record, returning `None` if its class is not `IN`.
    fn record(&mut self) -> Result<Option<Record>, DnsError> {
        let name = self.name()?;
        let kind = self.u16()?;
        let class = self.u16()?;
        let ttl = self.u32()?;
        let len = usize::from(self.u16()?);
        let start = self.at;
        let end = start.checked_add(len).ok_or(DnsError::Truncated)?;
        let bytes = self.bytes.get(start..end).ok_or(DnsError::Truncated)?;
        let prefix = self.bytes.get(..end).ok_or(DnsError::Truncated)?;
        self.at = end;
        if class & !TOP_BIT != CLASS_IN {
            return Ok(None);
        }
        let data = match kind {
            kind::A => Data::A(Ipv4Addr::from(exact_array::<4>(bytes)?)),
            kind::AAAA => Data::Aaaa(Ipv6Addr::from(exact_array::<16>(bytes)?)),
            kind::PTR => Data::Ptr(read_rdata_name(prefix, start, end)?),
            kind::SRV => {
                let header = bytes.first_chunk::<6>().ok_or(DnsError::Truncated)?;
                let [p0, p1, w0, w1, port0, port1] = *header;
                Data::Srv {
                    priority: u16::from_be_bytes([p0, p1]),
                    weight: u16::from_be_bytes([w0, w1]),
                    port: u16::from_be_bytes([port0, port1]),
                    target: read_rdata_name(prefix, start + 6, end)?,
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

fn exact_array<const N: usize>(bytes: &[u8]) -> Result<[u8; N], DnsError> {
    if bytes.len() < N {
        return Err(DnsError::Truncated);
    }
    <[u8; N]>::try_from(bytes).map_err(|_| DnsError::Record)
}

/// Reads a domain name inside RDATA bounded by `end`, verifying that the
/// inline representation ends at `end` with no trailing bytes.
fn read_rdata_name(prefix: &[u8], start: usize, end: usize) -> Result<Name, DnsError> {
    let (name, name_end) = read_name(prefix, start)?;
    if name_end != end {
        return Err(DnsError::Record);
    }
    Ok(name)
}

/// Decodes the domain name starting at `at` in `message`, returning the parsed
/// [`Name`] and the offset immediately following its inline representation.
///
/// Compression pointers must point strictly backward and may be followed at
/// most [`MAX_POINTERS`] times.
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

/// Decodes length-prefixed character strings from a `TXT` record payload.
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
        // "local" at offset 0, followed by "orbyt" + pointer to offset 0 at offset 7.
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
    fn rdata_overrun_and_extra_trailing_bytes_are_refused() {
        // 1 answer: root name (0), type A (1), class IN (1), ttl 60, rdlength 5 (invalid for A).
        let oversized_a = [
            0, 0, 0x84, 0, 0, 0, 0, 1, 0, 0, 0, 0, // header
            0, 0, 1, 0, 1, 0, 0, 0, 60, 0, 5, 10, 0, 0, 1, 99,
        ];
        assert_eq!(Message::read(&oversized_a), Err(DnsError::Record));

        // 2 answers where first PTR has rdlength=2 (`\x01a` without NUL), attempting to
        // spill into the second record's bytes.
        let ptr_overrun = [
            0, 0, 0x84, 0, 0, 0, 0, 2, 0, 0, 0, 0, // header
            0, 0, 12, 0, 1, 0, 0, 0, 60, 0, 2, 1, b'a', // PTR truncated inside RDATA
            0, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4, 10, 0, 0, 1, // next record
        ];
        assert_eq!(Message::read(&ptr_overrun), Err(DnsError::Truncated));

        // PTR with trailing garbage after the NUL terminator inside RDATA.
        let ptr_trailing = [
            0, 0, 0x84, 0, 0, 0, 0, 1, 0, 0, 0, 0, // header
            0, 0, 12, 0, 1, 0, 0, 0, 60, 0, 4, 1, b'a', 0, 0xff,
        ];
        assert_eq!(Message::read(&ptr_trailing), Err(DnsError::Record));
    }
}
