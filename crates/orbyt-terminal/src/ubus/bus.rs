//! Asynchronous Unix-socket connection to `ubusd` backed by dedicated reader
//! and writer pump tasks.

use std::{
    io,
    path::{Path, PathBuf},
    time::Duration,
};

use compio::{
    BufResult,
    buf::{IntoInner, IoBuf},
    io::{AsyncReadExt, AsyncWriteExt},
    net::UnixStream,
    runtime::{JoinHandle, spawn},
    time::timeout,
};
use futures_channel::mpsc;
use futures_util::{SinkExt, StreamExt};

use super::{
    FormatError,
    blobmsg::Table,
    message::{self, Incoming, Invocation, Method, PREFIX_LEN, Status},
};

/// Bounded channel capacity for decoded incoming `ubusd` messages.
const INCOMING_CAPACITY: usize = 16;

/// Bounded channel capacity for serialized outbound `ubusd` frames.
const OUTGOING_CAPACITY: usize = 64;

/// Maximum duration allowed for the initial `HELLO` greeting and root object
/// registration handshake with `ubusd`.
const HANDSHAKE_LIMIT: Duration = Duration::from_secs(10);

/// Transport or protocol failure on the `ubusd` connection.
#[derive(Debug, thiserror::Error)]
pub(crate) enum BusError {
    /// Connecting to `ubusd`'s Unix domain socket failed.
    #[error("cannot connect to ubusd at {}", path.display())]
    Connect {
        path: PathBuf,
        #[source]
        source: io::Error,
    },
    /// Reading from the `ubusd` stream failed.
    #[error("cannot read from ubusd")]
    Read(#[source] io::Error),
    /// Writing to the `ubusd` stream failed.
    #[error("cannot write to ubusd")]
    Write(#[source] io::Error),
    /// `ubusd` sent a frame that failed wire validation.
    #[error("ubusd sent a malformed message")]
    Malformed(#[source] FormatError),
    /// Serializing an outbound frame failed (for example, exceeding `UBUS_MAX_MSGLEN`).
    #[error("cannot write a message")]
    Encode(#[source] FormatError),
    /// First frame received from `ubusd` was not `UBUS_MSG_HELLO`.
    #[error("ubusd did not greet this client")]
    NoHello,
    /// `ubusd` closed the socket stream.
    #[error("ubusd closed the connection")]
    Closed,
    /// `ubusd` rejected `ADD_OBJECT` for `path`.
    #[error("ubusd refused to add {path} (status {status})")]
    AddObject { path: String, status: i32 },
}

/// Multiplexed connection to `ubusd`.
#[derive(Debug)]
pub(crate) struct Bus {
    incoming: mpsc::Receiver<Result<Incoming, BusError>>,
    outbox: Outbox,
    seq: u16,
    _reader: JoinHandle<()>,
    _writer: JoinHandle<()>,
}

/// Cloneable sender handle queuing serialized frames to `ubusd` in FIFO order.
#[derive(Debug, Clone)]
pub(crate) struct Outbox {
    sender: mpsc::Sender<Vec<u8>>,
}

impl Outbox {
    #[cfg(test)]
    pub(crate) fn for_test(sender: mpsc::Sender<Vec<u8>>) -> Self {
        Self { sender }
    }

    /// Enqueues `message` for transmission, awaiting capacity if the queue is
    /// full. Empty messages (suppressed `NO_REPLY` responses) are ignored.
    ///
    /// # Errors
    ///
    /// Returns [`BusError::Closed`] if the writer task has terminated.
    pub(crate) async fn send(&mut self, message: Vec<u8>) -> Result<(), BusError> {
        if message.is_empty() {
            return Ok(());
        }
        self.sender
            .send(message)
            .await
            .map_err(|_| BusError::Closed)
    }

    /// Serializes and enqueues a `DATA` + `STATUS` reply to `call`.
    ///
    /// # Errors
    ///
    /// Returns [`BusError::Encode`] if `data` exceeds `ubusd`'s message limit,
    /// or [`BusError::Closed`] if the connection closed.
    pub(crate) async fn reply(
        &mut self,
        call: &Invocation,
        data: Option<&Table>,
        status: Status,
    ) -> Result<(), BusError> {
        self.send(message::reply(call, data, status).map_err(BusError::Encode)?)
            .await
    }

    /// Serializes and enqueues a `NO_REPLY` subscriber notification on `object`.
    ///
    /// # Errors
    ///
    /// Same failure modes as [`Outbox::reply`].
    pub(crate) async fn notify(
        &mut self,
        object: u32,
        method: &str,
        data: &Table,
    ) -> Result<(), BusError> {
        self.send(message::notify(object, method, data).map_err(BusError::Encode)?)
            .await
    }
}

impl Bus {
    /// Connects to `ubusd` at `path` and verifies its initial `HELLO` greeting.
    ///
    /// # Errors
    ///
    /// Returns [`BusError`] if socket connection fails, the handshake times out,
    /// or `ubusd` does not begin with `HELLO`.
    pub(crate) async fn connect(path: &Path) -> Result<Self, BusError> {
        let stream = timeout(HANDSHAKE_LIMIT, UnixStream::connect(path))
            .await
            .map_err(|_| BusError::Connect {
                path: path.to_owned(),
                source: io::ErrorKind::TimedOut.into(),
            })?
            .map_err(|source| BusError::Connect {
                path: path.to_owned(),
                source,
            })?;
        let (mut reader, writer) = stream.into_split();
        let hello = timeout(HANDSHAKE_LIMIT, read_message(&mut reader))
            .await
            .map_err(|_| BusError::Read(io::ErrorKind::TimedOut.into()))??;
        let Incoming::Hello { client } = hello else {
            return Err(BusError::NoHello);
        };
        log::debug!("connected to ubusd as client {client:08x}");
        let (incoming_sender, incoming) = mpsc::channel(INCOMING_CAPACITY);
        let (sender, outgoing) = mpsc::channel(OUTGOING_CAPACITY);
        Ok(Self {
            incoming,
            outbox: Outbox { sender },
            seq: 0,
            _reader: spawn(read_messages(reader, incoming_sender.clone())),
            _writer: spawn(write_messages(writer, outgoing, incoming_sender)),
        })
    }

    /// Returns a cloneable [`Outbox`] for sending replies and notifications.
    pub(crate) fn outbox(&self) -> Outbox {
        self.outbox.clone()
    }

    /// Allocates the next wrapping 16-bit request sequence number.
    pub(crate) fn next_seq(&mut self) -> u16 {
        self.seq = self.seq.wrapping_add(1);
        self.seq
    }

    /// Enqueues a serialized outbound message.
    ///
    /// # Errors
    ///
    /// Returns [`BusError::Closed`] once the connection closes.
    pub(crate) async fn send(&mut self, message: Vec<u8>) -> Result<(), BusError> {
        self.outbox.send(message).await
    }

    /// Awaits the next decoded frame from `ubusd` (cancel-safe: buffered frames
    /// remain in the channel if the future is dropped before resolving).
    ///
    /// # Errors
    ///
    /// Yields the reader or writer failure once, followed by [`BusError::Closed`].
    pub(crate) async fn next(&mut self) -> Result<Incoming, BusError> {
        self.incoming.next().await.unwrap_or(Err(BusError::Closed))
    }

    /// Registers the initial root object at `path` with `methods` and returns
    /// its assigned object ID, discarding unrelated frames received beforehand.
    ///
    /// # Errors
    ///
    /// Returns [`BusError`] if registration times out, `ubusd` rejects the
    /// object, or the connection fails.
    pub(crate) async fn add_first_object(
        &mut self,
        path: &str,
        methods: &[Method],
    ) -> Result<u32, BusError> {
        let seq = self.next_seq();
        self.send(message::add_object(seq, path, methods).map_err(BusError::Encode)?)
            .await?;
        timeout(HANDSHAKE_LIMIT, async {
            let mut added = None;
            loop {
                let message = self.next().await?;
                match message {
                    Incoming::Data { seq: reply, object } if reply == seq => added = object,
                    Incoming::Status { seq: reply, status } if reply == seq => {
                        return added.filter(|_| status == 0).ok_or(BusError::AddObject {
                            path: path.to_owned(),
                            status,
                        });
                    }
                    Incoming::Hello { .. }
                    | Incoming::Status { .. }
                    | Incoming::Data { .. }
                    | Incoming::Invoke { .. }
                    | Incoming::Subscribers { .. }
                    | Incoming::Ignored { .. } => {
                        log::debug!(
                            "dropped frame before {path} registration completed: {message:?}"
                        );
                    }
                }
            }
        })
        .await
        .map_err(|_| BusError::Read(io::ErrorKind::TimedOut.into()))?
    }
}

async fn read_messages(
    mut stream: UnixStream,
    mut incoming: mpsc::Sender<Result<Incoming, BusError>>,
) {
    loop {
        let message = read_message(&mut stream).await;
        let failed = message.is_err();
        if incoming.send(message).await.is_err() || failed {
            return;
        }
    }
}

async fn read_message(stream: &mut UnixStream) -> Result<Incoming, BusError> {
    let BufResult(read, prefix) = stream.read_exact([0; PREFIX_LEN]).await;
    read.map_err(read_error)?;
    let (header, len) = message::read_prefix(prefix).map_err(BusError::Malformed)?;
    let BufResult(read, body) = stream
        .read_exact(Vec::with_capacity(len).slice(..len))
        .await;
    read.map_err(read_error)?;
    Incoming::decode(header, &body.into_inner()).map_err(BusError::Malformed)
}

fn read_error(error: io::Error) -> BusError {
    if error.kind() == io::ErrorKind::UnexpectedEof {
        BusError::Closed
    } else {
        BusError::Read(error)
    }
}

async fn write_messages(
    mut stream: UnixStream,
    mut outgoing: mpsc::Receiver<Vec<u8>>,
    mut incoming: mpsc::Sender<Result<Incoming, BusError>>,
) {
    while let Some(message) = outgoing.next().await {
        let BufResult(written, _) = stream.write_all(message).await;
        if let Err(error) = written {
            let _gone = incoming.send(Err(BusError::Write(error))).await;
            return;
        }
    }
}
