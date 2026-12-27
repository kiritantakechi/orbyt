//! Multicast link wrappers and socket-to-channel pump tasks.
//!
//! Pumping incoming UDP datagrams and accepted TCP streams into bounded
//! channels lets each responder's main `select!` loop multiplex datagrams,
//! connections, timers, and shutdown signals without cancelling an in-flight
//! socket read when another branch fires first.

use std::{io, net::SocketAddr, rc::Rc};

use compio::{
    BufResult,
    net::{TcpListener, TcpStream, UdpSocket},
    runtime::JoinHandle,
};
use futures_channel::mpsc;
use futures_util::SinkExt;

use crate::net::{self, Interface};

/// Maximum UDP payload size for mDNS (RFC 6762 §17 allows up to 9000 bytes;
/// SOAP-over-UDP messages are smaller).
const MAX_DATAGRAM: usize = 9000;

/// Multicast UDP socket joined to one address-family group on the target
/// interface.
#[derive(Debug)]
pub(crate) struct Link {
    pub(crate) socket: UdpSocket,
    pub(crate) group: SocketAddr,
}

impl Link {
    /// Opens a multicast UDP socket joined to `group` on `interface` with hop
    /// limit `ttl`.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if the socket cannot be created, bound, or
    /// joined to `group` on `interface`.
    pub(crate) fn join(interface: &Interface, group: SocketAddr, ttl: u32) -> io::Result<Self> {
        Ok(Self {
            socket: net::multicast_socket(interface, group, ttl)?,
            group,
        })
    }

    /// Transmits `message` to `to`, logging and discarding transient UDP send
    /// errors.
    pub(crate) async fn send(&self, to: SocketAddr, message: &[u8]) {
        let BufResult(sent, _) = self.socket.send_to(message.to_vec(), to).await;
        if let Err(error) = sent {
            log::debug!("cannot send to {to}: {error}");
        }
    }
}

/// Outbound UDP payload scheduled for delayed transmission on a link.
#[derive(Debug)]
pub(crate) struct Outgoing {
    /// Index into the protocol's `links` / `families` slice.
    pub(crate) link: usize,
    pub(crate) to: SocketAddr,
    pub(crate) message: Rc<[u8]>,
}

/// Inbound UDP datagram tagged with the link index it arrived on.
#[derive(Debug)]
pub(crate) struct Datagram {
    /// Index into the protocol's `links` / `families` slice.
    pub(crate) link: usize,
    pub(crate) bytes: Vec<u8>,
    pub(crate) from: SocketAddr,
}

/// Reads UDP datagrams from `socket` for link `link` and forwards them to
/// `datagrams` until a socket error occurs (which is forwarded once) or the
/// receiver closes.
pub(crate) async fn receive_datagrams(
    socket: UdpSocket,
    link: usize,
    mut datagrams: mpsc::Sender<io::Result<Datagram>>,
) {
    loop {
        let BufResult(received, bytes) = socket.recv_from(Vec::with_capacity(MAX_DATAGRAM)).await;
        let datagram = received.map(|(_, from)| Datagram { link, bytes, from });
        let failed = datagram.is_err();
        if datagrams.send(datagram).await.is_err() || failed {
            return;
        }
    }
}

/// Accepts TCP connections from `listener` and forwards them to `streams`
/// until an accept error occurs (which is forwarded once) or the receiver
/// closes.
pub(crate) async fn accept_streams(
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

/// Cancels and awaits every background reader/listener task so all owned
/// sockets and file descriptors close before the caller returns.
pub(crate) async fn stop_tasks(tasks: Vec<JoinHandle<()>>) {
    for task in tasks {
        _ = task.cancel().await;
    }
}
