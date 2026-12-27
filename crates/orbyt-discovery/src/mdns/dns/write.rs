//! Uncompressed DNS wire-format serializer.

use super::{CLASS_IN, Data, Label, Message, Name, TOP_BIT};

impl Message {
    /// Serializes the DNS message into uncompressed wire format.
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
            out.extend_from_slice(&class(question.unicast).to_be_bytes());
        }
        for record in self
            .answers
            .iter()
            .chain(&self.authorities)
            .chain(&self.additionals)
        {
            record.name.write(&mut out);
            out.extend_from_slice(&record.data.kind().to_be_bytes());
            out.extend_from_slice(&class(record.flush).to_be_bytes());
            out.extend_from_slice(&record.ttl.to_be_bytes());
            let mut data = Vec::new();
            record.data.write(&mut data);
            out.extend_from_slice(&count(data.len()).to_be_bytes());
            out.extend_from_slice(&data);
        }
        out
    }
}

impl Name {
    fn write(&self, out: &mut Vec<u8>) {
        for Label(label) in &self.labels {
            #[expect(
                clippy::cast_possible_truncation,
                reason = "Label::new caps every label at 63 bytes"
            )]
            out.push(label.len() as u8);
            out.extend_from_slice(label);
        }
        out.push(0);
    }
}

impl Data {
    fn write(&self, out: &mut Vec<u8>) {
        match self {
            Self::A(address) => out.extend_from_slice(&address.octets()),
            Self::Aaaa(address) => out.extend_from_slice(&address.octets()),
            Self::Ptr(name) => name.write(out),
            Self::Srv {
                priority,
                weight,
                port,
                target,
            } => {
                out.extend_from_slice(&priority.to_be_bytes());
                out.extend_from_slice(&weight.to_be_bytes());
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

/// Encodes `CLASS_IN` with the high bit (`QU` or `cache-flush`) optionally set.
fn class(is_top_bit_set: bool) -> u16 {
    if is_top_bit_set {
        CLASS_IN | TOP_BIT
    } else {
        CLASS_IN
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_text_record_is_one_empty_string() {
        let mut out = Vec::new();
        Data::Txt(vec![Vec::new()]).write(&mut out);
        assert_eq!(out, [0]);
    }
}
