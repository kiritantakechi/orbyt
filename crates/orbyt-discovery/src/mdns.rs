//! mDNS and DNS-SD (RFC 6762 and 6763), by which Finder finds the share:
//! the router's name as `<name>.local`, and its SMB service as
//! `<Name>._smb._tcp.local`. The responder probes its names before it takes
//! them, takes the next free one when another host has one, announces its
//! records, answers queries, and says goodbye when it stops.

mod dns;
mod records;
mod responder;

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
};

use compio::{
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::{mpsc, oneshot};
use futures_util::{FutureExt, StreamExt, select_biased};
use orbyt_daemon::OptionFutureExt as _;

use self::responder::Responder;
use crate::{
    host::Host,
    link::{self, Datagram, Link},
    net::{self, Interface},
};

/// mDNS's port.
const PORT: u16 = 5353;
/// mDNS's IPv4 group.
const GROUP_V4: Ipv4Addr = Ipv4Addr::new(224, 0, 0, 251);
/// mDNS's IPv6 group, link-local.
const GROUP_V6: Ipv6Addr = Ipv6Addr::new(0xff02, 0, 0, 0, 0, 0, 0, 0xfb);
/// The hop limit of every mDNS message (RFC 6762 §11).
const TTL: u32 = 255;
/// How many datagrams wait for the loop.
const QUEUE_CAPACITY: usize = 16;

/// What woke the loop.
#[derive(Debug)]
enum Event {
    Stop,
    Datagram(Option<io::Result<Datagram>>),
    Timer,
}

/// Announces `host` on `interface` until `stop`, then says goodbye.
///
/// # Errors
///
/// When a socket cannot be opened or read, or every name is taken.
pub(crate) async fn serve(
    host: &Host,
    interface: &Interface,
    mut stop: oneshot::Receiver<()>,
) -> io::Result<()> {
    let links = open_links(host, interface)?;
    let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE_CAPACITY);
    let mut readers: Vec<JoinHandle<()>> = Vec::new();
    for (index, link) in links.iter().enumerate() {
        readers.push(spawn(link::receive_datagrams(
            link.socket.clone(),
            index,
            datagram_sender.clone(),
        )));
        // Answers to the probes, which ask for them unicast, and unicast
        // queries come to the address the multicast leaves from.
        readers.push(spawn(link::receive_datagrams(
            net::unicast_socket(interface, link.group)?,
            index,
            datagram_sender.clone(),
        )));
    }
    drop(datagram_sender);
    let mut responder = Responder::new(host, &links);
    loop {
        let event = select_biased! {
            _ = stop => Event::Stop,
            datagram = datagrams.next() => Event::Datagram(datagram),
            () = responder.next_due().map(sleep_until).or_pending().fuse() => Event::Timer,
        };
        match event {
            Event::Stop => {
                responder.say_goodbye().await;
                return Ok(());
            }
            Event::Datagram(Some(datagram)) => responder.receive(&datagram?),
            Event::Datagram(None) => return Err(io::Error::other("a socket's reader stopped")),
            Event::Timer => responder.catch_up().await?,
        }
    }
}

/// Joins mDNS's group in each family the router has an address in.
fn open_links(host: &Host, interface: &Interface) -> io::Result<Vec<Link>> {
    let groups = [
        host.ipv4().next().map(|_| IpAddr::V4(GROUP_V4)),
        host.ipv6().next().map(|_| IpAddr::V6(GROUP_V6)),
    ];
    groups
        .into_iter()
        .flatten()
        .map(|group| Link::join(interface, SocketAddr::new(group, PORT), TTL))
        .collect()
}
