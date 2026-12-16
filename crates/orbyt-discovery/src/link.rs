//! A protocol's links, one for each address family it is announced in, and
//! the tasks that read their sockets into queues, so that a protocol's loop
//! waits for a datagram, a connection, a timer and a stop at once and loses
//! no datagram or connection when another of them comes first.

use std::{io, net::SocketAddr, rc::Rc};

use compio::{
    BufResult,
    net::{TcpListener, TcpStream, UdpSocket},
};
use futures_channel::mpsc;
use futures_util::SinkExt;

use crate::net::{self, Interface};

/// The largest datagram either protocol takes: mDNS allows 9000 bytes, and
/// SOAP-over-UDP's messages are smaller.
const MAX_DATAGRAM: usize = 9000;

/// One of the address families a protocol is announced in: its multicast
/// socket, and the group it joined.
#[derive(Debug)]
pub(crate) struct Link {
    pub(crate) socket: UdpSocket,
    pub(crate) group: SocketAddr,
}

impl Link {
    /// Joins `group` on `interface`, its multicast leaving with `ttl`.
    ///
    /// # Errors
    ///
    /// When the socket cannot be made, as when `interface` has no address
    /// of `group`'s family.
    pub(crate) fn join(interface: &Interface, group: SocketAddr, ttl: u32) -> io::Result<Self> {
        Ok(Self {
            socket: net::multicast_socket(interface, group, ttl)?,
            group,
        })
    }

    /// Sends `message` to `to`. A datagram that cannot go is lost, as UDP's
    /// are.
    pub(crate) async fn send(&self, to: SocketAddr, message: &[u8]) {
        let BufResult(sent, _) = self.socket.send_to(message.to_vec(), to).await;
        if let Err(error) = sent {
            log::debug!("cannot send to {to}: {error}");
        }
    }
}

/// A message to send on one of a protocol's links.
#[derive(Debug)]
pub(crate) struct Outgoing {
    /// Which link, by its place among the protocol's.
    pub(crate) link: usize,
    pub(crate) to: SocketAddr,
    pub(crate) message: Rc<[u8]>,
}

/// A datagram, and where it came from.
#[derive(Debug)]
pub(crate) struct Datagram {
    /// Which of the protocol's links it came in on, by any of its sockets.
    pub(crate) link: usize,
    /// Its bytes.
    pub(crate) bytes: Vec<u8>,
    /// Its sender.
    pub(crate) from: SocketAddr,
}

/// Receives datagrams on `socket`, of the protocol's `link`th link, into
/// `datagrams` until receiving fails, which is sent too, or the queue is
/// gone.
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

/// Accepts connections on `listener` into `streams` until accepting fails,
/// which is sent too, or the queue is gone.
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
