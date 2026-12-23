//! WS-Discovery, by which Windows's Network folder finds computers: a Hello
//! when the router starts and a Bye when it stops, multicast; answers to
//! probes and resolves, unicast; and the metadata that names the router and
//! its workgroup, over HTTP.

mod metadata;
mod responder;
mod soap;

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
};

use compio::{
    net::TcpStream,
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::{mpsc, oneshot};
use futures_util::{FutureExt, StreamExt, select_biased, stream::FuturesUnordered};
use orbyt_daemon::OptionFutureExt as _;

use self::{responder::Responder, soap::Endpoint};
use crate::{
    host::Host,
    link::{self, Datagram, Link},
    net::{self, Interface},
};

/// SOAP-over-UDP's port.
const PORT: u16 = 3702;
/// SOAP-over-UDP's IPv4 group.
const GROUP_V4: Ipv4Addr = Ipv4Addr::new(239, 255, 255, 250);
/// SOAP-over-UDP's IPv6 group, link-local.
const GROUP_V6: Ipv6Addr = Ipv6Addr::new(0xff02, 0, 0, 0, 0, 0, 0, 0xc);
/// The port of the metadata exchange, as Windows's own WSD uses.
const HTTP_PORT: u16 = 5357;
/// SOAP-over-UDP's multicast hop limit: the link alone.
const TTL: u32 = 1;

/// How many metadata requests are answered at once.
const MAX_ANSWERING: usize = 8;
/// How many datagrams or connections wait for the loop.
const QUEUE_CAPACITY: usize = 16;

/// One of the families the router is announced in: its link, and where the
/// router's metadata is in that family.
#[derive(Debug)]
struct Family {
    link: Link,
    xaddrs: String,
}

/// What woke the loop.
#[derive(Debug)]
enum Event {
    Stop,
    Datagram(Option<io::Result<Datagram>>),
    Stream(Option<io::Result<TcpStream>>),
    Answered,
    Timer,
}

/// Announces `host` on `interface` until `stop`, then says goodbye.
///
/// # Errors
///
/// When a socket cannot be opened or read.
pub(crate) async fn serve(
    host: &Host,
    interface: &Interface,
    mut stop: oneshot::Receiver<()>,
) -> io::Result<()> {
    let endpoint = Endpoint {
        uuid: host.endpoint(),
        host: host.name.clone(),
        workgroup: host.workgroup.clone(),
    };
    let families = open_links(host, interface, &endpoint.uuid)?;
    let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE_CAPACITY);
    let (stream_sender, mut streams) = mpsc::channel(QUEUE_CAPACITY);
    let mut readers: Vec<JoinHandle<()>> = Vec::new();
    for (index, Family { link, .. }) in families.iter().enumerate() {
        readers.push(spawn(link::receive_datagrams(
            link.socket.clone(),
            index,
            datagram_sender.clone(),
        )));
        let unspecified = match link.group.ip() {
            IpAddr::V4(_) => IpAddr::V4(Ipv4Addr::UNSPECIFIED),
            IpAddr::V6(_) => IpAddr::V6(Ipv6Addr::UNSPECIFIED),
        };
        readers.push(spawn(link::accept_streams(
            net::listener(interface, unspecified, HTTP_PORT)?,
            stream_sender.clone(),
        )));
    }
    drop((datagram_sender, stream_sender));
    let mut responder = Responder::new(&endpoint, &families)?;
    responder.say_hello()?;
    let mut answering = FuturesUnordered::new();
    loop {
        let event = select_biased! {
            _ = stop => Event::Stop,
            datagram = datagrams.next() => Event::Datagram(datagram),
            stream = streams.next() => Event::Stream(stream),
            () = answering.select_next_some() => Event::Answered,
            () = responder.next_due().map(sleep_until).or_pending().fuse() => Event::Timer,
        };
        match event {
            Event::Stop => return responder.say_goodbye().await,
            Event::Datagram(Some(datagram)) => responder.receive(&datagram?)?,
            Event::Stream(Some(stream)) => {
                if answering.len() < MAX_ANSWERING {
                    answering.push(metadata::answer(stream?, &endpoint));
                }
            }
            Event::Datagram(None) | Event::Stream(None) => {
                return Err(io::Error::other("a socket's reader stopped"));
            }
            Event::Answered => {}
            Event::Timer => responder.send_due().await,
        }
    }
}

/// Joins SOAP-over-UDP's group in each family the router's metadata can be
/// reached in: IPv4, and IPv6 by an address that is not link-local, which a
/// URL cannot carry without its zone.
fn open_links(host: &Host, interface: &Interface, uuid: &str) -> io::Result<Vec<Family>> {
    let xaddrs = |addresses: Vec<String>| {
        addresses
            .iter()
            .map(|address| format!("http://{address}:{HTTP_PORT}/{uuid}"))
            .collect::<Vec<_>>()
            .join(" ")
    };
    let ipv4: Vec<String> = host.ipv4().map(|address| address.to_string()).collect();
    let ipv6: Vec<String> = host
        .ipv6()
        .filter(|address| !address.is_unicast_link_local())
        .map(|address| format!("[{address}]"))
        .collect();
    [(IpAddr::V4(GROUP_V4), ipv4), (IpAddr::V6(GROUP_V6), ipv6)]
        .into_iter()
        .filter(|(_, addresses)| !addresses.is_empty())
        .map(|(group, addresses)| {
            Ok(Family {
                link: Link::join(interface, SocketAddr::new(group, PORT), TTL)?,
                xaddrs: xaddrs(addresses),
            })
        })
        .collect()
}
