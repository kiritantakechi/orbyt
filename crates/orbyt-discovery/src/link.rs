//! The tasks that read sockets into queues, so that a protocol's loop waits
//! for a datagram, a connection, a timer and a stop at once and loses no
//! datagram or connection when another of them comes first.

use std::{io, net::SocketAddr};

use compio::{
    BufResult,
    net::{TcpListener, TcpStream, UdpSocket},
};
use futures_channel::mpsc;
use futures_util::SinkExt;

/// The largest datagram either protocol takes: mDNS allows 9000 bytes, and
/// SOAP-over-UDP's messages are smaller.
const MAX_DATAGRAM: usize = 9000;

/// A datagram, and where it came from.
#[derive(Debug)]
pub(crate) struct Datagram {
    /// Which of the protocol's sockets it came in on.
    pub(crate) socket: usize,
    /// Its bytes.
    pub(crate) bytes: Vec<u8>,
    /// Its sender.
    pub(crate) from: SocketAddr,
}

/// Reads `socket`, the protocol's `index`th, into `datagrams` until reading
/// fails, which is sent too, or the queue is gone.
pub(crate) async fn read_datagrams(
    socket: UdpSocket,
    index: usize,
    mut datagrams: mpsc::Sender<io::Result<Datagram>>,
) {
    loop {
        let BufResult(received, bytes) = socket.recv_from(Vec::with_capacity(MAX_DATAGRAM)).await;
        let datagram = received.map(|(_, from)| Datagram {
            socket: index,
            bytes,
            from,
        });
        let failed = datagram.is_err();
        if datagrams.send(datagram).await.is_err() || failed {
            return;
        }
    }
}

/// Accepts connections on `listener` into `streams` until accepting fails,
/// which is sent too, or the queue is gone.
pub(crate) async fn accept(
    listener: TcpListener,
    mut streams: mpsc::Sender<io::Result<TcpStream>>,
) {
    loop {
        let stream = listener.accept().await.map(|(stream, _)| stream);
        let failed = stream.is_err();
        if streams.send(stream).await.is_err() || failed {
            return;
        }
    }
}
