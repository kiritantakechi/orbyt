//! Pure-Rust `ubusd` wire client implementing `libubox`'s `blob` and `blobmsg`
//! binary encodings and the `ubus` Unix-socket protocol.

mod blob;
mod blobmsg;
mod bus;
mod message;

pub(crate) use self::{
    blobmsg::{ArgType, Table, Value},
    bus::{Bus, BusError, Outbox},
    message::{Incoming, Invocation, Method, Status, add_object, remove_object},
};

/// Wire-format encoding or decoding error for `ubus`, `blob`, or `blobmsg` packets.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(crate) enum FormatError {
    /// Buffer ended mid-header or mid-value.
    #[error("the message ends inside a header or a value")]
    Truncated,
    /// Attribute or packet length is invalid or exceeds `UBUS_MAX_MSGLEN`.
    #[error("length {0} does not fit")]
    Length(usize),
    /// Table or array entry lacked the extended `blobmsg` header flag.
    #[error("an argument is not blobmsg")]
    NotBlobmsg,
    /// Field name or string value contained invalid UTF-8.
    #[error("a string is not UTF-8")]
    Utf8,
    /// Nested tables or arrays exceeded the maximum recursion depth.
    #[error("arguments nest too deep")]
    TooDeep,
    /// Unrecognized `blobmsg` type tag.
    #[error("unknown blobmsg type {0}")]
    UnknownType(u8),
    /// `ubus` wire header version other than `0`.
    #[error("unknown protocol version {0}")]
    Version(u8),
    /// Required `ubus` message attribute omitted or shorter than its fixed width.
    #[error("attribute {0} is missing")]
    Missing(u8),
}
