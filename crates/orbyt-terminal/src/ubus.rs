//! A client of ubusd, written from ubus's and libubox's sources rather than
//! linked to libubus: the blob and blobmsg formats, the messages, and the
//! connection.

mod blob;
mod blobmsg;
mod bus;
mod message;

pub(crate) use self::{
    blobmsg::{ArgType, Table, Value},
    bus::{Bus, BusError, Outbox},
    message::{Incoming, Invocation, Method, Status, add_object, remove_object},
};

/// Why bytes are not a well-formed message, or a message cannot be written.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(crate) enum FormatError {
    /// The bytes end inside a header or a value.
    #[error("the message ends inside a header or a value")]
    Truncated,
    /// A length is shorter than its header or longer than what holds it, or
    /// a message is longer than ubusd takes.
    #[error("length {0} does not fit")]
    Length(usize),
    /// An argument has no name.
    #[error("an argument is not blobmsg")]
    NotBlobmsg,
    /// A name or a string is not UTF-8.
    #[error("a string is not UTF-8")]
    Utf8,
    /// Tables and arrays nest deeper than is read.
    #[error("arguments nest too deep")]
    TooDeep,
    /// A blobmsg type libubox does not define.
    #[error("unknown blobmsg type {0}")]
    UnknownType(u8),
    /// A protocol version other than ubus's 0.
    #[error("unknown protocol version {0}")]
    Version(u8),
    /// An attribute the message needs is missing or too short.
    #[error("attribute {0} is missing")]
    Missing(u8),
}
