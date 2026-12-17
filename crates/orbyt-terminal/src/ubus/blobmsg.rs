//! blobmsg: blob attributes of a type and a name, the form of every argument
//! and reply on ubus, and what uhttpd turns JSON into.

use super::{
    FormatError,
    blob::{self, Attr, BlobBuf},
};

/// The types of blobmsg (libubox's `enum blobmsg_type`).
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

/// How deep tables and arrays may nest in what is read; json-c, which
/// parses uhttpd's requests, stops at 32.
const MAX_DEPTH: usize = 32;

/// The length of a name's header: its 16-bit length.
const NAME_LEN_LEN: usize = 2;

/// A value of blobmsg, as libubox's JSON conversion makes them: a boolean
/// is an 8-bit integer, and a number an integer of 32 bits or of 64.
#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Value {
    /// Named values.
    Table(Table),
    /// Values without names.
    Array(Vec<Value>),
    /// A string.
    String(String),
    /// An 8-bit integer, which is how blobmsg writes a boolean.
    Bool(bool),
    /// A 16-bit or 32-bit integer.
    Int32(i32),
    /// A 64-bit integer.
    Int64(i64),
    /// A double.
    Double(f64),
}

impl Value {
    /// The value as an integer, whatever its width.
    pub(crate) fn as_integer(&self) -> Option<i64> {
        match self {
            Self::Int32(value) => Some(i64::from(*value)),
            Self::Int64(value) => Some(*value),
            Self::Table(_) | Self::Array(_) | Self::String(_) | Self::Bool(_) | Self::Double(_) => {
                None
            }
        }
    }

    /// The value as a string.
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

/// The type of a method's argument: the types of blobmsg an object here
/// asks for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum ArgType {
    /// A string.
    String,
    /// A 32-bit integer.
    Int32,
    /// A 64-bit integer.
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

/// Named values, in the order they were written.
#[derive(Debug, Clone, Default, PartialEq)]
pub(crate) struct Table {
    entries: Vec<(String, Value)>,
}

impl Table {
    /// The table with `value` added under `name`.
    #[must_use]
    pub(crate) fn with(mut self, name: &str, value: Value) -> Self {
        self.entries.push((name.to_owned(), value));
        self
    }

    /// The first value named `name`.
    pub(crate) fn get(&self, name: &str) -> Option<&Value> {
        self.entries
            .iter()
            .find_map(|(entry, value)| (entry == name).then_some(value))
    }

    /// Reads the table whose entries are `bytes`.
    pub(super) fn decode(bytes: &[u8]) -> Result<Self, FormatError> {
        decode_table(bytes, 0)
    }

    /// Writes the table's entries to `buf`. A name longer than 65535 bytes is
    /// cut there.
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
        .unwrap_or_default();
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
    let name_len = u16::try_from(name.len()).unwrap_or(u16::MAX);
    buf.extend(&name_len.to_be_bytes());
    buf.extend(
        name.as_bytes()
            .get(..usize::from(name_len))
            .unwrap_or_default(),
    );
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
        // blobmsg_add_u32(&b, "id", 7) as libubox writes it.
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
