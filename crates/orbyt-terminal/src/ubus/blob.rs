//! `libubox` `blob` binary attribute container format: 4-byte aligned nested
//! attributes prefixed by a 7-bit ID, 1-bit `BLOB_ATTR_EXTENDED` flag, and
//! 24-bit big-endian byte length.

use super::FormatError;

/// High bit of byte 0 indicating an extended `blobmsg` header.
const EXTENDED: u8 = 0x80;
/// Maximum 24-bit attribute length representable in a `blob_attr` header.
const MAX_LEN: u32 = 0x00ff_ffff;

/// Byte width of `struct blob_attr` (included in the attribute's encoded length).
pub(super) const HEADER_LEN: usize = 4;

/// Borrowed `blob` attribute slice parsed from a buffer.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Attr<'a> {
    /// 7-bit attribute ID (`ubus_msg_attr` or `blobmsg_type`).
    pub(super) id: u8,
    /// `true` when `BLOB_ATTR_EXTENDED` is set (`blobmsg` named attribute).
    pub(super) extended: bool,
    /// Unpadded payload slice following the 4-byte header.
    pub(super) data: &'a [u8],
}

/// Returns an iterator over sequential `blob` attributes in `bytes`.
pub(super) fn attrs(bytes: &[u8]) -> Attrs<'_> {
    Attrs { rest: bytes }
}

/// Iterator over sequential `blob` attributes, halting after the first error.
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

/// Extracts the 24-bit big-endian total attribute length from `header`.
pub(super) fn raw_len(header: [u8; HEADER_LEN]) -> usize {
    let [_, high, middle, low] = header;
    usize::from(high) << 16 | usize::from(middle) << 8 | usize::from(low)
}

/// Parses the first attribute from `bytes`, returning `(attr, remaining_slice)`.
fn split_attr(bytes: &[u8]) -> Result<(Attr<'_>, &[u8]), FormatError> {
    let (header, _) = bytes
        .split_first_chunk::<HEADER_LEN>()
        .ok_or(FormatError::Truncated)?;
    let [top, ..] = *header;
    let len = raw_len(*header);
    let data = bytes.get(HEADER_LEN..len).ok_or(FormatError::Length(len))?;
    // Trailing alignment padding may be omitted after the final attribute in a buffer.
    let rest = bytes.get(padded(len)..).unwrap_or_default();
    let attr = Attr {
        id: top & !EXTENDED,
        extended: top & EXTENDED != 0,
        data,
    };
    Ok((attr, rest))
}

/// Rounds `len` up to the next 4-byte `BLOB_ATTR_ALIGN` boundary.
pub(super) fn padded(len: usize) -> usize {
    len.next_multiple_of(4)
}

/// Growable buffer for serializing nested `blob` attributes via
/// [`BlobBuf::open`] and [`BlobBuf::close`].
///
/// Individual 24-bit headers saturate at [`MAX_LEN`], and the outer message
/// encoder ([`super::message::MAX_LEN`], 1 MiB) rejects oversized packets
/// before transmission.
#[derive(Debug, Default)]
pub(super) struct BlobBuf {
    bytes: Vec<u8>,
}

/// Token marking an open nested attribute in a [`BlobBuf`], finalized by
/// [`BlobBuf::close`].
#[derive(Debug)]
#[must_use = "an opened attribute must be finalized with BlobBuf::close"]
pub(super) struct Nest {
    start: usize,
}

impl BlobBuf {
    /// Appends a complete leaf attribute containing `data`.
    pub(super) fn put(&mut self, id: u8, extended: bool, data: &[u8]) {
        let nest = self.open(id, extended);
        self.bytes.extend_from_slice(data);
        self.close(nest);
    }

    /// Reserves a 4-byte header for a nested or streaming attribute.
    pub(super) fn open(&mut self, id: u8, extended: bool) -> Nest {
        let start = self.bytes.len();
        let flag = if extended { EXTENDED } else { 0 };
        self.bytes
            .extend_from_slice(&[flag | (id & !EXTENDED), 0, 0, 0]);
        Nest { start }
    }

    /// Backfills the 24-bit length of `nest` and pads the buffer to 4-byte alignment.
    #[expect(
        clippy::needless_pass_by_value,
        reason = "consuming Nest guarantees each attribute is closed at most once"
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

    /// Appends raw payload bytes without padding.
    pub(super) fn extend(&mut self, bytes: &[u8]) {
        self.bytes.extend_from_slice(bytes);
    }

    /// Zero-pads the buffer to a 4-byte boundary.
    pub(super) fn pad(&mut self) {
        self.bytes.resize(padded(self.bytes.len()), 0);
    }

    /// Consumes the builder and returns the encoded byte vector.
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
