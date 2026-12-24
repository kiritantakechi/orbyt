//! The connection to ubusd: one task reads messages, one writes them, and
//! the owner of the [`Bus`] takes what was read in order.

use std::{
    io,
    path::{Path, PathBuf},
};

use compio::{
    BufResult,
    buf::{IntoInner, IoBuf},
    io::{AsyncReadExt, AsyncWriteExt},
    net::UnixStream,
    runtime::{JoinHandle, spawn},
};
use futures_channel::mpsc;
use futures_util::{SinkExt, StreamExt};

use super::{
    FormatError,
    blobmsg::Table,
    message::{self, Incoming, Invocation, Method, PREFIX_LEN, Status},
};

/// How many messages wait for the owner before the reader stops reading.
const INCOMING_CAPACITY: usize = 16;

/// How many messages wait for the writer before their senders wait.
const OUTGOING_CAPACITY: usize = 64;

/// Why the connection to ubusd failed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum BusError {
    /// ubusd's socket refused the connection.
    #[error("cannot connect to ubusd at {}", path.display())]
    Connect {
        /// The socket.
        path: PathBuf,
        /// Why.
        source: io::Error,
    },
    /// Reading from ubusd failed.
    #[error("cannot read from ubusd")]
    Read(#[source] io::Error),
    /// Writing to ubusd failed.
    #[error("cannot write to ubusd")]
    Write(#[source] io::Error),
    /// ubusd sent a message this client cannot read.
    #[error("ubusd sent a malformed message")]
    Malformed(#[source] FormatError),
    /// This client made a message ubusd would not take.
    #[error("cannot write a message")]
    Encode(#[source] FormatError),
    /// ubusd's first message was not its greeting.
    #[error("ubusd did not greet this client")]
    NoHello,
    /// ubusd closed the connection.
    #[error("ubusd closed the connection")]
    Closed,
    /// ubusd refused an object.
    #[error("ubusd refused to add {path} (status {status})")]
    AddObject {
        /// The object's path.
        path: String,
        /// ubusd's status.
        status: i32,
    },
}

/// A connection to ubusd.
#[derive(Debug)]
pub(crate) struct Bus {
    incoming: mpsc::Receiver<Result<Incoming, BusError>>,
    outbox: Outbox,
    seq: u16,
    _reader: JoinHandle<()>,
    _writer: JoinHandle<()>,
}

/// Where messages to ubusd are sent, in order, from any task.
#[derive(Debug, Clone)]
pub(crate) struct Outbox {
    sender: mpsc::Sender<Vec<u8>>,
}

impl Outbox {
    /// Queues `message`, waiting while the queue is full. An empty message
    /// is a reply that was not asked for, and is dropped.
    ///
    /// # Errors
    ///
    /// [`BusError::Closed`] once the connection is gone.
    pub(crate) async fn send(&mut self, message: Vec<u8>) -> Result<(), BusError> {
        if message.is_empty() {
            return Ok(());
        }
        self.sender
            .send(message)
            .await
            .map_err(|_| BusError::Closed)
    }

    /// Queues the reply to `call`: `data`, when there is any, and `status`.
    ///
    /// # Errors
    ///
    /// [`BusError::Encode`] when `data` is longer than ubusd takes, and
    /// [`BusError::Closed`] once the connection is gone.
    pub(crate) async fn reply(
        &mut self,
        call: &Invocation,
        data: Option<&Table>,
        status: Status,
    ) -> Result<(), BusError> {
        self.send(message::reply(call, data, status).map_err(BusError::Encode)?)
            .await
    }

    /// Queues a notification of `object`'s subscribers.
    ///
    /// # Errors
    ///
    /// As [`Outbox::reply`].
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
    /// Connects to ubusd at `path` and reads its greeting.
    ///
    /// # Errors
    ///
    /// When the socket refuses the connection, or ubusd does not greet.
    pub(crate) async fn connect(path: &Path) -> Result<Self, BusError> {
        let stream = UnixStream::connect(path)
            .await
            .map_err(|source| BusError::Connect {
                path: path.to_owned(),
                source,
            })?;
        let (mut reader, writer) = stream.into_split();
        let Incoming::Hello { client } = read_message(&mut reader).await? else {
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

    /// Where messages to ubusd are sent from other tasks.
    pub(crate) fn outbox(&self) -> Outbox {
        self.outbox.clone()
    }

    /// The sequence number of this client's next request.
    pub(crate) fn next_seq(&mut self) -> u16 {
        self.seq = self.seq.wrapping_add(1);
        self.seq
    }

    /// Queues `message`.
    ///
    /// # Errors
    ///
    /// [`BusError::Closed`] once the connection is gone.
    pub(crate) async fn send(&mut self, message: Vec<u8>) -> Result<(), BusError> {
        self.outbox.send(message).await
    }

    /// The next message from ubusd.
    ///
    /// Cancelling the wait loses nothing: the message stays queued.
    ///
    /// # Errors
    ///
    /// The reader's or the writer's failure, once; then [`BusError::Closed`].
    pub(crate) async fn next(&mut self) -> Result<Incoming, BusError> {
        self.incoming.next().await.unwrap_or(Err(BusError::Closed))
    }

    /// Adds an object at `path` and returns its id. For the first object
    /// alone: every other message read before the reply is dropped.
    ///
    /// # Errors
    ///
    /// When ubusd refuses the object or the connection fails.
    pub(crate) async fn add_first_object(
        &mut self,
        path: &str,
        methods: &[Method],
    ) -> Result<u32, BusError> {
        let seq = self.next_seq();
        self.send(message::add_object(seq, path, methods).map_err(BusError::Encode)?)
            .await?;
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
                    log::debug!("dropped before {path} was added: {message:?}");
                }
            }
        }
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
            // The owner learns of the failure as it learns of the reader's;
            // an owner that is gone needs to learn nothing.
            let _gone = incoming.send(Err(BusError::Write(error))).await;
            return;
        }
    }
}
