//! `ubus` message framing: 8-byte transport header followed by a single outer
//! `blob` container holding `ubusmsg.h` attributes.

use super::{
    FormatError,
    blob::{self, BlobBuf},
    blobmsg::{ArgType, Table, Value},
};

/// Wire length of `struct ubus_msghdr` (version, type, seq, peer).
pub(super) const HEADER_LEN: usize = 8;

/// Fixed prefix read to determine total frame length (`ubus_msghdr` + outer `blob_attr`).
pub(super) const PREFIX_LEN: usize = HEADER_LEN + blob::HEADER_LEN;

/// Maximum `ubus` frame size enforced by `ubusd` (`UBUS_MAX_MSGLEN`).
pub(super) const MAX_LEN: usize = 1 << 20;

/// `enum ubus_msg_type` wire constants.
mod kind {
    pub(super) const HELLO: u8 = 0;
    pub(super) const STATUS: u8 = 1;
    pub(super) const DATA: u8 = 2;
    pub(super) const INVOKE: u8 = 5;
    pub(super) const ADD_OBJECT: u8 = 6;
    pub(super) const REMOVE_OBJECT: u8 = 7;
    pub(super) const NOTIFY: u8 = 10;
}

/// `enum ubus_msg_attr` wire constants.
mod attr {
    pub(super) const STATUS: u8 = 1;
    pub(super) const OBJPATH: u8 = 2;
    pub(super) const OBJID: u8 = 3;
    pub(super) const METHOD: u8 = 4;
    pub(super) const SIGNATURE: u8 = 6;
    pub(super) const DATA: u8 = 7;
    pub(super) const ACTIVE: u8 = 9;
    pub(super) const NO_REPLY: u8 = 10;
    /// `UBUS_ATTR_MAX` upper bound on recognized attribute IDs.
    pub(super) const END: usize = 14;
}

/// `enum ubus_msg_status` RPC status codes returned to callers.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Status {
    /// Request succeeded (`UBUS_STATUS_OK`).
    Ok,
    /// Missing or invalid method argument (`UBUS_STATUS_INVALID_ARGUMENT`).
    InvalidArgument,
    /// Unknown method name (`UBUS_STATUS_METHOD_NOT_FOUND`).
    MethodNotFound,
    /// Target terminal ID does not exist (`UBUS_STATUS_NOT_FOUND`).
    NotFound,
    /// Caller's LuCI session does not own the terminal (`UBUS_STATUS_PERMISSION_DENIED`).
    PermissionDenied,
    /// Session input queue is full (`UBUS_STATUS_TIMEOUT`).
    Timeout,
    /// Internal execution failure (`UBUS_STATUS_UNKNOWN_ERROR`).
    UnknownError,
    /// Maximum concurrent terminal limit reached (`UBUS_STATUS_NO_MEMORY`).
    NoMemory,
}

impl Status {
    fn code(self) -> i32 {
        match self {
            Self::Ok => 0,
            Self::InvalidArgument => 2,
            Self::MethodNotFound => 3,
            Self::NotFound => 4,
            Self::PermissionDenied => 6,
            Self::Timeout => 7,
            Self::UnknownError => 9,
            Self::NoMemory => 11,
        }
    }
}

/// Parsed 8-byte `ubus` message header.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Header {
    kind: u8,
    seq: u16,
    peer: u32,
}

/// Decodes the 12-byte frame prefix into `(Header, body_byte_len)`.
pub(super) fn read_prefix(prefix: [u8; PREFIX_LEN]) -> Result<(Header, usize), FormatError> {
    let [version, kind, seq @ .., p0, p1, p2, p3, top, l0, l1, l2] = prefix;
    let raw_len = blob::raw_len([top, l0, l1, l2]);
    if version != 0 {
        return Err(FormatError::Version(version));
    }
    if raw_len < blob::HEADER_LEN || HEADER_LEN + raw_len > MAX_LEN {
        return Err(FormatError::Length(raw_len));
    }
    let header = Header {
        kind,
        seq: u16::from_be_bytes(seq),
        peer: u32::from_be_bytes([p0, p1, p2, p3]),
    };
    Ok((header, raw_len - blob::HEADER_LEN))
}

/// Addressing metadata for an incoming RPC `INVOKE` call needed to send its reply.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Invocation {
    seq: u16,
    caller: u32,
    pub(crate) object: u32,
    /// Invoked method name (non-UTF-8 bytes are replaced with `U+FFFD` so the
    /// call still receives a `MethodNotFound` reply rather than dropping the bus).
    pub(crate) method: String,
    no_reply: bool,
}

#[cfg(test)]
impl Invocation {
    pub(crate) fn for_test(seq: u16) -> Self {
        Self {
            seq,
            caller: 1,
            object: 1,
            method: "input".to_owned(),
            no_reply: false,
        }
    }
}

/// Decoded `ubusd` message dispatched to the server loop.
#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Incoming {
    /// Initial `HELLO` frame assigning this client's peer ID.
    Hello { client: u32 },
    /// Terminal `STATUS` frame completing a request originated by this client.
    Status { seq: u16, status: i32 },
    /// `DATA` payload preceding `STATUS` on a request originated by this client.
    Data { seq: u16, object: Option<u32> },
    /// Incoming RPC `INVOKE` targeting one of this client's objects.
    ///
    /// Argument decoding errors are isolated per call (`Err(FormatError)`)
    /// because `ubusd` forwards caller `DATA` payloads verbatim.
    Invoke {
        call: Invocation,
        args: Result<Table, FormatError>,
    },
    /// Subscriber status update (`UBUS_MSG_NOTIFY` carrying `UBUS_ATTR_ACTIVE`).
    Subscribers { object: u32, active: bool },
    /// Message type not acted upon by this client.
    Ignored { kind: u8 },
}

impl Incoming {
    /// Decodes a message body given its parsed prefix `header`.
    pub(super) fn decode(header: Header, body: &[u8]) -> Result<Self, FormatError> {
        let attrs = Attrs::read(body)?;
        let message = match header.kind {
            kind::HELLO => Self::Hello {
                client: header.peer,
            },
            kind::STATUS => Self::Status {
                seq: header.seq,
                status: attrs.i32(attr::STATUS)?,
            },
            kind::DATA => Self::Data {
                seq: header.seq,
                object: attrs.u32(attr::OBJID).ok(),
            },
            kind::INVOKE => Self::Invoke {
                call: Invocation {
                    seq: header.seq,
                    caller: header.peer,
                    object: attrs.u32(attr::OBJID)?,
                    method: attrs.string(attr::METHOD)?,
                    no_reply: attrs.flag(attr::NO_REPLY),
                },
                args: attrs
                    .get(attr::DATA)
                    .map_or(Ok(Table::default()), Table::decode),
            },
            kind::NOTIFY if attrs.get(attr::ACTIVE).is_some() => Self::Subscribers {
                object: attrs.u32(attr::OBJID)?,
                active: attrs.flag(attr::ACTIVE),
            },
            kind => Self::Ignored { kind },
        };
        Ok(message)
    }
}

/// Indexed view over top-level `ubus_msg_attr` attributes of one message.
#[derive(Debug)]
struct Attrs<'a> {
    by_id: [Option<&'a [u8]>; attr::END],
}

impl<'a> Attrs<'a> {
    fn read(body: &'a [u8]) -> Result<Self, FormatError> {
        let mut by_id = [None; attr::END];
        for attr in blob::attrs(body) {
            let attr = attr?;
            // Skip higher attribute IDs added by newer `ubus` releases, matching `libubus`.
            if let Some(slot) = by_id.get_mut(usize::from(attr.id)) {
                *slot = Some(attr.data);
            }
        }
        Ok(Self { by_id })
    }

    fn get(&self, id: u8) -> Option<&'a [u8]> {
        self.by_id.get(usize::from(id)).copied().flatten()
    }

    fn bytes<const N: usize>(&self, id: u8) -> Result<[u8; N], FormatError> {
        self.get(id)
            .and_then(<[u8]>::first_chunk::<N>)
            .copied()
            .ok_or(FormatError::Missing(id))
    }

    fn u32(&self, id: u8) -> Result<u32, FormatError> {
        self.bytes(id).map(u32::from_be_bytes)
    }

    fn i32(&self, id: u8) -> Result<i32, FormatError> {
        self.bytes(id).map(i32::from_be_bytes)
    }

    fn flag(&self, id: u8) -> bool {
        self.bytes::<1>(id).is_ok_and(|[flag]| flag != 0)
    }

    fn string(&self, id: u8) -> Result<String, FormatError> {
        let bytes = self.get(id).ok_or(FormatError::Missing(id))?;
        let end = bytes
            .iter()
            .position(|byte| *byte == 0)
            .unwrap_or(bytes.len());
        Ok(String::from_utf8_lossy(bytes.get(..end).unwrap_or_default()).into_owned())
    }
}

/// Method signature advertised in `UBUS_ATTR_SIGNATURE` (visible via `ubus -v list`).
#[derive(Debug, Clone, Copy)]
pub(crate) struct Method {
    pub(crate) name: &'static str,
    pub(crate) args: &'static [(&'static str, ArgType)],
}

/// Encodes an `ADD_OBJECT` request for `path` with `methods`.
///
/// Always includes `UBUS_ATTR_SIGNATURE` (even when `methods` is empty),
/// because `ubusd` omits untyped objects from name lookups.
pub(crate) fn add_object(seq: u16, path: &str, methods: &[Method]) -> Result<Vec<u8>, FormatError> {
    let mut buf = BlobBuf::default();
    put_string(&mut buf, attr::OBJPATH, path);
    let signature = buf.open(attr::SIGNATURE, false);
    let table = methods.iter().fold(Table::default(), |table, method| {
        let args = method
            .args
            .iter()
            .fold(Table::default(), |args, (name, arg)| {
                args.with(name, Value::Int32(arg.kind().into()))
            });
        table.with(method.name, Value::Table(args))
    });
    table.encode(&mut buf);
    buf.close(signature);
    encode(kind::ADD_OBJECT, seq, 0, buf)
}

/// Encodes a `REMOVE_OBJECT` request for `object`.
pub(crate) fn remove_object(seq: u16, object: u32) -> Result<Vec<u8>, FormatError> {
    let mut buf = BlobBuf::default();
    buf.put(attr::OBJID, false, &object.to_be_bytes());
    encode(kind::REMOVE_OBJECT, seq, 0, buf)
}

/// Encodes the reply to `call` (an optional `DATA` frame followed by `STATUS`),
/// returning an empty buffer when `call.no_reply` is set.
pub(super) fn reply(
    call: &Invocation,
    data: Option<&Table>,
    status: Status,
) -> Result<Vec<u8>, FormatError> {
    if call.no_reply {
        return Ok(Vec::new());
    }
    let mut bytes = match data {
        Some(data) => {
            let mut buf = BlobBuf::default();
            buf.put(attr::OBJID, false, &call.object.to_be_bytes());
            let nest = buf.open(attr::DATA, false);
            data.encode(&mut buf);
            buf.close(nest);
            encode(kind::DATA, call.seq, call.caller, buf)?
        }
        None => Vec::new(),
    };
    let mut buf = BlobBuf::default();
    buf.put(attr::STATUS, false, &status.code().to_be_bytes());
    buf.put(attr::OBJID, false, &call.object.to_be_bytes());
    bytes.extend(encode(kind::STATUS, call.seq, call.caller, buf)?);
    Ok(bytes)
}

/// Encodes a `NO_REPLY` `NOTIFY` broadcast to `object`'s subscribers.
pub(super) fn notify(object: u32, method: &str, data: &Table) -> Result<Vec<u8>, FormatError> {
    let mut buf = BlobBuf::default();
    buf.put(attr::OBJID, false, &object.to_be_bytes());
    put_string(&mut buf, attr::METHOD, method);
    let nest = buf.open(attr::DATA, false);
    data.encode(&mut buf);
    buf.close(nest);
    buf.put(attr::NO_REPLY, false, &[1]);
    encode(kind::NOTIFY, 0, object, buf)
}

fn put_string(buf: &mut BlobBuf, id: u8, string: &str) {
    let nest = buf.open(id, false);
    buf.extend(string.as_bytes());
    buf.extend(&[0]);
    buf.close(nest);
}

/// Wraps `attrs` in the outer `blob` container and prepends the 8-byte `ubus` header.
fn encode(kind: u8, seq: u16, peer: u32, attrs: BlobBuf) -> Result<Vec<u8>, FormatError> {
    let attrs = attrs.into_bytes();
    let len = PREFIX_LEN + attrs.len();
    if len > MAX_LEN {
        return Err(FormatError::Length(len));
    }
    let mut bytes = Vec::with_capacity(len);
    bytes.extend_from_slice(&[0, kind]);
    bytes.extend_from_slice(&seq.to_be_bytes());
    bytes.extend_from_slice(&peer.to_be_bytes());
    let mut outer = BlobBuf::default();
    outer.put(0, false, &attrs);
    bytes.extend(outer.into_bytes());
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(bytes: &[u8]) -> Incoming {
        let (prefix, _) = bytes.split_first_chunk::<PREFIX_LEN>().unwrap();
        let (header, len) = read_prefix(*prefix).unwrap();
        let body = bytes.get(PREFIX_LEN..PREFIX_LEN + len).unwrap();
        Incoming::decode(header, body).unwrap()
    }

    fn invocation() -> Invocation {
        Invocation {
            seq: 9,
            caller: 0x1234,
            object: 0x55,
            method: "open".to_owned(),
            no_reply: false,
        }
    }

    fn invoke(method: &[u8], args: impl FnOnce(&mut BlobBuf)) -> Vec<u8> {
        let mut buf = BlobBuf::default();
        buf.put(attr::OBJID, false, &0x55_u32.to_be_bytes());
        buf.put(attr::METHOD, false, method);
        let nest = buf.open(attr::DATA, false);
        args(&mut buf);
        buf.close(nest);
        encode(kind::INVOKE, 9, 0x1234, buf).unwrap()
    }

    #[test]
    fn reply_is_data_then_status() {
        let data = Table::default().with("id", Value::String("ab".to_owned()));
        let bytes = reply(&invocation(), Some(&data), Status::Ok).unwrap();
        let (prefix, _) = bytes.split_first_chunk::<PREFIX_LEN>().unwrap();
        let (header, len) = read_prefix(*prefix).unwrap();
        assert_eq!(
            header,
            Header {
                kind: kind::DATA,
                seq: 9,
                peer: 0x1234
            }
        );
        let status = bytes.get(PREFIX_LEN + len..).unwrap();
        assert_eq!(read(status), Incoming::Status { seq: 9, status: 0 });
    }

    #[test]
    fn reply_to_a_call_without_one_is_empty() {
        let call = Invocation {
            no_reply: true,
            ..invocation()
        };
        assert_eq!(reply(&call, None, Status::Ok).unwrap(), Vec::<u8>::new());
    }

    #[test]
    fn notification_of_subscribers_reads_as_such() {
        let mut buf = BlobBuf::default();
        buf.put(attr::OBJID, false, &7_u32.to_be_bytes());
        buf.put(attr::ACTIVE, false, &[1]);
        let bytes = encode(kind::NOTIFY, 3, 0, buf).unwrap();
        assert_eq!(
            read(&bytes),
            Incoming::Subscribers {
                object: 7,
                active: true
            }
        );
    }

    #[test]
    fn invocation_carries_its_arguments() {
        let args = Table::default().with("rows", Value::Int32(24));
        assert_eq!(
            read(&invoke(b"open\0", |buf| args.encode(buf))),
            Incoming::Invoke {
                call: invocation(),
                args: Ok(args),
            }
        );
    }

    #[test]
    fn arguments_that_cannot_be_read_leave_their_call() {
        // Malformed inputs (such as blobmsg type 0 or non-UTF-8 strings) fail
        // only the individual call's argument decode.
        for (id, payload, error) in [
            (0, &b""[..], FormatError::UnknownType(0)),
            (3, &b"\xe9\0"[..], FormatError::Utf8),
        ] {
            let read = read(&invoke(b"open\0", |buf| {
                buf.put(id, true, &[&b"\0\x04rows\0\0"[..], payload].concat());
            }));
            assert_eq!(
                read,
                Incoming::Invoke {
                    call: invocation(),
                    args: Err(error),
                }
            );
        }
    }

    #[test]
    fn method_that_is_not_utf8_leaves_its_call() {
        let Incoming::Invoke { call, .. } = read(&invoke(b"op\xe9n\0", |_| {})) else {
            panic!("invocation did not decode as Incoming::Invoke");
        };
        assert_eq!(call.method, "op\u{fffd}n");
    }

    #[test]
    fn add_object_without_methods_carries_an_empty_signature() {
        let bytes = add_object(4, "orbyt.terminal.ab", &[]).unwrap();
        let (prefix, _) = bytes.split_first_chunk::<PREFIX_LEN>().unwrap();
        let (_, len) = read_prefix(*prefix).unwrap();
        let attrs = Attrs::read(bytes.get(PREFIX_LEN..PREFIX_LEN + len).unwrap()).unwrap();
        assert_eq!(attrs.get(attr::SIGNATURE), Some(&[][..]));
    }

    #[test]
    fn version_other_than_zero_is_refused() {
        let mut prefix = [0; PREFIX_LEN];
        prefix[0] = 1;
        assert_eq!(read_prefix(prefix), Err(FormatError::Version(1)));
    }

    #[test]
    fn message_past_the_limit_is_refused() {
        let mut prefix = [0; PREFIX_LEN];
        prefix[9..].copy_from_slice(&[0x10, 0, 0]);
        assert_eq!(read_prefix(prefix), Err(FormatError::Length(0x10_0000)));
    }

    #[test]
    fn add_object_carries_the_path_and_signature() {
        let methods = [Method {
            name: "open",
            args: &[("rows", ArgType::Int32)],
        }];
        let bytes = add_object(4, "orbyt.terminal", &methods).unwrap();
        let (prefix, _) = bytes.split_first_chunk::<PREFIX_LEN>().unwrap();
        let (header, len) = read_prefix(*prefix).unwrap();
        assert_eq!(
            header,
            Header {
                kind: kind::ADD_OBJECT,
                seq: 4,
                peer: 0
            }
        );
        let attrs = Attrs::read(bytes.get(PREFIX_LEN..PREFIX_LEN + len).unwrap()).unwrap();
        assert_eq!(attrs.string(attr::OBJPATH).unwrap(), "orbyt.terminal");
        let signature = Table::decode(attrs.get(attr::SIGNATURE).unwrap()).unwrap();
        let open = Table::default().with("rows", Value::Int32(5));
        assert_eq!(signature, Table::default().with("open", Value::Table(open)));
    }
}
