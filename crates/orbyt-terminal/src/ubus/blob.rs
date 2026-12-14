//! libubox's blob format: attributes of a 7-bit id and a 24-bit length,
//! padded to four bytes, which nest.

use super::FormatError;

/// The bit of a header's first byte that marks the attribute as blobmsg's;
/// the other seven are its id.
const EXTENDED: u8 = 0x80;
/// The largest length a header's other three bytes hold.
const MAX_LEN: u32 = 0x00ff_ffff;

/// The length of an attribute's header, which its length counts.
pub(super) const HEADER_LEN: usize = 4;

/// One attribute of a buffer, borrowed from it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Attr<'a> {
    /// The attribute's id: an attribute of ubus's, or a type of blobmsg's.
    pub(super) id: u8,
    /// Whether the attribute is blobmsg's, whose data starts with a name.
    pub(super) extended: bool,
    /// What follows the header, without the padding.
    pub(super) data: &'a [u8],
}

/// The attributes of `bytes`, in order; the first malformed one ends them.
pub(super) fn attrs(bytes: &[u8]) -> Attrs<'_> {
    Attrs { rest: bytes }
}

/// The iterator [`attrs`] returns.
#[derive(Debug)]
pub(super) struct Attrs<'a> {
    rest: &'a [u8],
}

impl<'a> Iterator for Attrs<'a> {
    type Item = Result<Attr<'a>, FormatError>;

    fn next(&mut self) -> Option<Self::Item> {
        if self.rest.is_empty() {
            return None;
        }
        let split = split_attr(self.rest);
        self.rest = match split {
            Ok((_, rest)) => rest,
            Err(_) => &[],
        };
        Some(split.map(|(attr, _)| attr))
    }
}

/// The length of an attribute's header and data as its header states it.
pub(super) fn raw_len(header: [u8; HEADER_LEN]) -> usize {
    let [_, high, middle, low] = header;
    usize::from(high) << 16 | usize::from(middle) << 8 | usize::from(low)
}

/// Splits the first attribute off `bytes`: the attribute, and what follows
/// its padding.
fn split_attr(bytes: &[u8]) -> Result<(Attr<'_>, &[u8]), FormatError> {
    let (header, _) = bytes
        .split_first_chunk::<HEADER_LEN>()
        .ok_or(FormatError::Truncated)?;
    let [top, ..] = *header;
    let len = raw_len(*header);
    let data = bytes.get(HEADER_LEN..len).ok_or(FormatError::Length(len))?;
    // The last attribute of a buffer may end without its padding.
    let rest = bytes.get(padded(len)..).unwrap_or_default();
    let attr = Attr {
        id: top & !EXTENDED,
        extended: top & EXTENDED != 0,
        data,
    };
    Ok((attr, rest))
}

/// `len` rounded up to the alignment of attributes.
pub(super) fn padded(len: usize) -> usize {
    len.next_multiple_of(4)
}

/// A buffer that attributes are written to, nested by [`BlobBuf::open`] and
/// [`BlobBuf::close`].
///
/// A length past 24 bits saturates; the size check of a whole message
/// ([`super::message::MAX_LEN`]) refuses it before it is sent.
#[derive(Debug, Default)]
pub(super) struct BlobBuf {
    bytes: Vec<u8>,
}

/// An attribute opened by [`BlobBuf::open`], to be closed by
/// [`BlobBuf::close`].
#[derive(Debug)]
#[must_use = "an opened attribute has the length of its header alone until it is closed"]
pub(super) struct Nest {
    start: usize,
}

impl BlobBuf {
    /// Appends an attribute of `data`.
    pub(super) fn put(&mut self, id: u8, extended: bool, data: &[u8]) {
        let nest = self.open(id, extended);
        self.bytes.extend_from_slice(data);
        self.close(nest);
    }

    /// Appends the header of an attribute whose data is written next.
    pub(super) fn open(&mut self, id: u8, extended: bool) -> Nest {
        let start = self.bytes.len();
        let flag = if extended { EXTENDED } else { 0 };
        self.bytes
            .extend_from_slice(&[flag | (id & !EXTENDED), 0, 0, 0]);
        Nest { start }
    }

    /// Writes the length of `nest`, which is everything written since it was
    /// opened, and pads it.
    #[expect(
        clippy::needless_pass_by_value,
        reason = "taking the nest closes it once"
    )]
    pub(super) fn close(&mut self, nest: Nest) {
        let Nest { start } = nest;
        let len = self.bytes.len() - start;
        let len = u32::try_from(len).map_or(MAX_LEN, |len| len.min(MAX_LEN));
        let [_, high, middle, low] = len.to_be_bytes();
        if let Some([_, header @ ..]) = self
            .bytes
            .get_mut(start..)
            .and_then(<[u8]>::first_chunk_mut::<HEADER_LEN>)
        {
            *header = [high, middle, low];
        }
        self.pad();
    }

    /// Appends raw bytes, which the caller pads.
    pub(super) fn extend(&mut self, bytes: &[u8]) {
        self.bytes.extend_from_slice(bytes);
    }

    /// Appends zeros up to the alignment of attributes.
    pub(super) fn pad(&mut self) {
        self.bytes.resize(padded(self.bytes.len()), 0);
    }

    /// The bytes written.
    pub(super) fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn attribute_round_trips() {
        let mut buf = BlobBuf::default();
        buf.put(3, false, b"abcde");
        buf.put(7, true, &[]);
        let bytes = buf.into_bytes();
        assert_eq!(bytes.len(), 4 + 8 + 4);
        let read: Vec<_> = attrs(&bytes).collect::<Result<_, _>>().unwrap();
        assert_eq!(
            read,
            [
                Attr {
                    id: 3,
                    extended: false,
                    data: b"abcde"
                },
                Attr {
                    id: 7,
                    extended: true,
                    data: b""
                },
            ]
        );
    }

    #[test]
    fn nested_length_counts_the_children() {
        let mut buf = BlobBuf::default();
        let nest = buf.open(6, false);
        buf.put(1, false, b"x");
        buf.close(nest);
        let bytes = buf.into_bytes();
        let outer = attrs(&bytes).next().unwrap().unwrap();
        assert_eq!(outer.data.len(), 8);
        assert_eq!(attrs(outer.data).count(), 1);
    }

    #[test]
    fn length_past_the_buffer_is_refused() {
        let bytes = [0, 0, 0, 12, 1, 2, 3, 4];
        assert_eq!(attrs(&bytes).next(), Some(Err(FormatError::Length(12))));
    }

    #[test]
    fn length_shorter_than_a_header_is_refused() {
        let bytes = [0, 0, 0, 2];
        assert_eq!(attrs(&bytes).next(), Some(Err(FormatError::Length(2))));
    }

    #[test]
    fn missing_padding_of_the_last_attribute_is_accepted() {
        let bytes = [0, 0, 0, 5, 9];
        let attr = attrs(&bytes).next().unwrap().unwrap();
        assert_eq!(attr.data, [9]);
    }
}
