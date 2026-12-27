//! `libubox` `blobmsg` codec: typed, named attributes used for `ubus` RPC
//! arguments, replies, and notifications.

use super::{
    FormatError,
    blob::{self, Attr, BlobBuf},
};

/// `libubox` `enum blobmsg_type` wire tags.
mod kind {
    pub(super) const ARRAY: u8 = 1;
    pub(super) const TABLE: u8 = 2;
    pub(super) const STRING: u8 = 3;
    pub(super) const INT64: u8 = 4;
    pub(super) const INT32: u8 = 5;
    pub(super) const INT16: u8 = 6;
    pub(super) const INT8: u8 = 7;
    pub(super) const DOUBLE: u8 = 8;
}

/// Maximum nesting depth accepted when decoding `blobmsg` tables and arrays
/// (matching `json-c`'s default 32-level limit in `uhttpd`).
const MAX_DEPTH: usize = 32;

/// Byte width of `struct blobmsg_hdr`'s big-endian `namelen` prefix.
const NAME_LEN_LEN: usize = 2;

/// Decoded `blobmsg` value following `libubox`'s JSON mapping conventions.
#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Value {
    /// Ordered key-value map.
    Table(Table),
    /// Positional value list.
    Array(Vec<Value>),
    /// UTF-8 string.
    String(String),
    /// Boolean encoded as `BLOBMSG_TYPE_INT8`.
    Bool(bool),
    /// 16-bit or 32-bit signed integer.
    Int32(i32),
    /// 64-bit signed integer.
    Int64(i64),
    /// IEEE 754 double-precision float.
    Double(f64),
}

impl Value {
    /// Returns the integer value widened to `i64` for `Int32` or `Int64`.
    pub(crate) fn as_integer(&self) -> Option<i64> {
        match self {
            Self::Int32(value) => Some(i64::from(*value)),
            Self::Int64(value) => Some(*value),
            Self::Table(_) | Self::Array(_) | Self::String(_) | Self::Bool(_) | Self::Double(_) => {
                None
            }
        }
    }

    /// Returns the string slice if `self` is [`Value::String`].
    pub(crate) fn as_str(&self) -> Option<&str> {
        match self {
            Self::String(value) => Some(value),
            Self::Table(_)
            | Self::Array(_)
            | Self::Bool(_)
            | Self::Int32(_)
            | Self::Int64(_)
            | Self::Double(_) => None,
        }
    }

    fn kind(&self) -> u8 {
        match self {
            Self::Table(_) => kind::TABLE,
            Self::Array(_) => kind::ARRAY,
            Self::String(_) => kind::STRING,
            Self::Bool(_) => kind::INT8,
            Self::Int32(_) => kind::INT32,
            Self::Int64(_) => kind::INT64,
            Self::Double(_) => kind::DOUBLE,
        }
    }
}

/// Subset of `blobmsg` types advertised in `orbyt.terminal` method signatures.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum ArgType {
    String,
    Int32,
    Int64,
}

impl ArgType {
    pub(super) fn kind(self) -> u8 {
        match self {
            Self::String => kind::STRING,
            Self::Int32 => kind::INT32,
            Self::Int64 => kind::INT64,
        }
    }
}

/// Ordered sequence of named `blobmsg` entries.
#[derive(Debug, Clone, Default, PartialEq)]
pub(crate) struct Table {
    entries: Vec<(String, Value)>,
}

impl Table {
    /// Appends `(name, value)` to the table.
    #[must_use]
    pub(crate) fn with(mut self, name: &str, value: Value) -> Self {
        self.entries.push((name.to_owned(), value));
        self
    }

    /// Returns the first entry matching `name`, if any.
    pub(crate) fn get(&self, name: &str) -> Option<&Value> {
        self.entries
            .iter()
            .find_map(|(entry, value)| (entry == name).then_some(value))
    }

    /// Decodes a `blobmsg` table from `bytes`.
    pub(super) fn decode(bytes: &[u8]) -> Result<Self, FormatError> {
        decode_table(bytes, 0)
    }

    /// Encodes all entries into `buf`, truncating names longer than 65,535
    /// bytes on a valid UTF-8 character boundary.
    pub(super) fn encode(&self, buf: &mut BlobBuf) {
        self.entries
            .iter()
            .for_each(|(name, value)| encode_entry(buf, name, value));
    }
}

fn decode_table(bytes: &[u8], depth: usize) -> Result<Table, FormatError> {
    let entries = blob::attrs(bytes)
        .map(|attr| decode_entry(attr?, depth))
        .collect::<Result<_, _>>()?;
    Ok(Table { entries })
}

fn decode_entry(attr: Attr<'_>, depth: usize) -> Result<(String, Value), FormatError> {
    if !attr.extended {
        return Err(FormatError::NotBlobmsg);
    }
    let (name_len, rest) = attr
        .data
        .split_first_chunk::<NAME_LEN_LEN>()
        .ok_or(FormatError::Truncated)?;
    let name_len = usize::from(u16::from_be_bytes(*name_len));
    let name = rest.get(..name_len).ok_or(FormatError::Truncated)?;
    if rest.get(name_len) != Some(&0) {
        return Err(FormatError::Truncated);
    }
    let payload = attr
        .data
        .get(blob::padded(NAME_LEN_LEN + name_len + 1)..)
        .ok_or(FormatError::Truncated)?;
    let name = String::from_utf8(name.to_vec()).map_err(|_| FormatError::Utf8)?;
    Ok((name, decode_value(attr.id, payload, depth)?))
}

fn decode_value(kind: u8, payload: &[u8], depth: usize) -> Result<Value, FormatError> {
    let nested = depth + 1;
    if nested > MAX_DEPTH {
        return Err(FormatError::TooDeep);
    }
    let value = match kind {
        kind::TABLE => Value::Table(decode_table(payload, nested)?),
        kind::ARRAY => Value::Array(
            blob::attrs(payload)
                .map(|attr| decode_entry(attr?, nested).map(|(_, value)| value))
                .collect::<Result<_, _>>()?,
        ),
        kind::STRING => {
            let end = payload
                .iter()
                .position(|byte| *byte == 0)
                .ok_or(FormatError::Truncated)?;
            let string = payload.get(..end).unwrap_or_default();
            Value::String(String::from_utf8(string.to_vec()).map_err(|_| FormatError::Utf8)?)
        }
        kind::INT8 => Value::Bool(*payload.first().ok_or(FormatError::Truncated)? != 0),
        kind::INT16 => Value::Int32(i16::from_be_bytes(*first_chunk(payload)?).into()),
        kind::INT32 => Value::Int32(i32::from_be_bytes(*first_chunk(payload)?)),
        kind::INT64 => Value::Int64(i64::from_be_bytes(*first_chunk(payload)?)),
        kind::DOUBLE => Value::Double(f64::from_bits(u64::from_be_bytes(*first_chunk(payload)?))),
        other => return Err(FormatError::UnknownType(other)),
    };
    Ok(value)
}

fn first_chunk<const N: usize>(payload: &[u8]) -> Result<&[u8; N], FormatError> {
    payload.first_chunk::<N>().ok_or(FormatError::Truncated)
}

fn encode_entry(buf: &mut BlobBuf, name: &str, value: &Value) {
    let nest = buf.open(value.kind(), true);
    let end = name.floor_char_boundary(usize::from(u16::MAX));
    let truncated = name.get(..end).unwrap_or_default();
    let name_len = u16::try_from(truncated.len()).unwrap_or(u16::MAX);
    buf.extend(&name_len.to_be_bytes());
    buf.extend(truncated.as_bytes());
    buf.extend(&[0]);
    buf.pad();
    match value {
        Value::Table(table) => table.encode(buf),
        Value::Array(values) => values.iter().for_each(|value| encode_entry(buf, "", value)),
        Value::String(string) => {
            buf.extend(string.as_bytes());
            buf.extend(&[0]);
        }
        Value::Bool(value) => buf.extend(&[u8::from(*value)]),
        Value::Int32(value) => buf.extend(&value.to_be_bytes()),
        Value::Int64(value) => buf.extend(&value.to_be_bytes()),
        Value::Double(value) => buf.extend(&value.to_bits().to_be_bytes()),
    }
    buf.close(nest);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn round_trip(table: &Table) -> Table {
        let mut buf = BlobBuf::default();
        table.encode(&mut buf);
        Table::decode(&buf.into_bytes()).unwrap()
    }

    #[test]
    fn every_type_round_trips() {
        let table = Table::default()
            .with("text", Value::String("ls -l\r".to_owned()))
            .with("yes", Value::Bool(true))
            .with("rows", Value::Int32(-24))
            .with("received", Value::Int64(1 << 40))
            .with("ratio", Value::Double(0.5))
            .with(
                "list",
                Value::Array(vec![Value::Int32(1), Value::String(String::new())]),
            )
            .with(
                "nested",
                Value::Table(Table::default().with("a", Value::Int32(1))),
            );
        assert_eq!(round_trip(&table), table);
    }

    #[test]
    fn table_matches_libubox_bytes() {
        // Wire bytes emitted by `blobmsg_add_u32(&b, "id", 7)` in `libubox`.
        let mut buf = BlobBuf::default();
        Table::default()
            .with("id", Value::Int32(7))
            .encode(&mut buf);
        assert_eq!(
            buf.into_bytes(),
            [0x85, 0, 0, 16, 0, 2, b'i', b'd', 0, 0, 0, 0, 0, 0, 0, 7]
        );
    }

    #[test]
    fn integer_of_any_width_reads_as_one() {
        assert_eq!(Value::Int32(3).as_integer(), Some(3));
        assert_eq!(Value::Int64(1 << 33).as_integer(), Some(1 << 33));
        assert_eq!(Value::Bool(true).as_integer(), None);
    }

    #[test]
    fn string_without_its_terminator_is_refused() {
        let bytes = [0x83, 0, 0, 10, 0, 1, b's', 0, b'a', b'b'];
        assert_eq!(Table::decode(&bytes), Err(FormatError::Truncated));
    }

    #[test]
    fn unpadded_blobmsg_name_header_is_refused() {
        // `BLOBMSG_TYPE_TABLE` with name "id" (`namelen=2`): `blobmsg_hdrlen(2)` is 8,
        // so an `attr.data` of only 5 bytes (`\0\x02id\0`) is truncated.
        let bytes = [0x82, 0, 0, 9, 0, 2, b'i', b'd', 0];
        assert_eq!(Table::decode(&bytes), Err(FormatError::Truncated));
    }

    #[test]
    fn overlong_multibyte_utf8_name_truncates_on_char_boundary() {
        // 32,768 two-byte `é` characters = 65,536 bytes (> u16::MAX = 65,535).
        // Truncating at byte 65,535 would split the final `é`; `floor_char_boundary`
        // cuts cleanly at 65,534 bytes (32,767 characters).
        let long_name = "é".repeat(32_768);
        let decoded = round_trip(&Table::default().with(&long_name, Value::Int32(1)));
        let expected_name = "é".repeat(32_767);
        assert_eq!(decoded.get(&expected_name), Some(&Value::Int32(1)));
    }

    #[test]
    fn nesting_past_the_limit_is_refused() {
        let mut table = Table::default();
        for _ in 0..=MAX_DEPTH {
            table = Table::default().with("t", Value::Table(table));
        }
        let mut buf = BlobBuf::default();
        table.encode(&mut buf);
        assert_eq!(Table::decode(&buf.into_bytes()), Err(FormatError::TooDeep));
    }

    #[test]
    fn attribute_of_ubus_inside_a_table_is_refused() {
        let mut buf = BlobBuf::default();
        buf.put(3, false, b"x\0");
        assert_eq!(
            Table::decode(&buf.into_bytes()),
            Err(FormatError::NotBlobmsg)
        );
    }
}
