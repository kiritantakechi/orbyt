//! WS-Discovery target service responder advertising the router to Windows
//! Explorer: multicast `Hello` and `Bye` over SOAP-over-UDP, unicast
//! `ProbeMatches` and `ResolveMatches`, and HTTP WS-Transfer metadata exchange
//! on TCP port 5357.

mod metadata;
mod responder;
mod soap;

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
};

use compio::{
    net::{TcpListener, TcpStream},
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::mpsc;
use futures_util::{
    FutureExt, StreamExt, future::FusedFuture, select_biased, stream::FuturesUnordered,
};
use orbyt_daemon::OptionFutureExt as _;

use self::{responder::Responder, soap::Endpoint};
use crate::{
    host::Host,
    link::{self, Datagram, Link},
    net::{self, Interface},
};

/// Standard SOAP-over-UDP WS-Discovery port.
const PORT: u16 = 3702;
/// Administrative/link-local IPv4 WS-Discovery multicast group.
const GROUP_V4: Ipv4Addr = Ipv4Addr::new(239, 255, 255, 250);
/// Link-local IPv6 WS-Discovery multicast group.
const GROUP_V6: Ipv6Addr = Ipv6Addr::new(0xff02, 0, 0, 0, 0, 0, 0, 0xc);
/// Standard HTTP port used by Windows WSD metadata exchange (`WSDAPI`).
const HTTP_PORT: u16 = 5357;
/// Multicast hop limit restricting SOAP-over-UDP to the local link.
const TTL: u32 = 1;

/// Maximum concurrent HTTP metadata connections processed at once.
const MAX_ANSWERING: usize = 8;
/// Capacity of inbound datagram and accepted TCP connection channels.
const QUEUE_CAPACITY: usize = 16;

/// Per-address-family multicast link and space-separated `XAddrs` metadata URLs.
#[derive(Debug)]
struct Family {
    link: Link,
    xaddrs: String,
}

/// Event waking the WS-Discovery loop.
#[derive(Debug)]
enum Event {
    Stop,
    Datagram(Option<io::Result<Datagram>>),
    Stream(Option<io::Result<TcpStream>>),
    Answered,
    Timer,
}

/// Announces `host` via WS-Discovery on `interface` until `stop` resolves,
/// sends `Bye`, and cancels all reader and listener tasks before returning.
///
/// # Errors
///
/// Returns an [`io::Error`] if a socket or TCP listener cannot be opened,
/// kernel randomness fails, or an active socket task reports an error.
pub(crate) async fn serve(
    host: &Host,
    interface: &Interface,
    stop: impl FusedFuture + Unpin,
) -> io::Result<()> {
    let endpoint = Endpoint {
        uuid: host.endpoint(),
        host: host.name.clone(),
        workgroup: host.workgroup.clone(),
    };
    let families = open_links(host, interface, &endpoint.uuid)?;
    // Bind every HTTP listener before spawning background tasks so partial
    // bind failures never leave orphaned tasks holding ports open.
    let listeners = families
        .iter()
        .map(|Family { link, .. }| {
            let unspecified = match link.group.ip() {
                IpAddr::V4(_) => IpAddr::V4(Ipv4Addr::UNSPECIFIED),
                IpAddr::V6(_) => IpAddr::V6(Ipv6Addr::UNSPECIFIED),
            };
            net::listener(interface, unspecified, HTTP_PORT)
        })
        .collect::<io::Result<Vec<TcpListener>>>()?;
    let mut responder = Responder::new(&endpoint, &families)?;
    responder.say_hello()?;
    let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE_CAPACITY);
    let (stream_sender, mut streams) = mpsc::channel(QUEUE_CAPACITY);
    let mut readers: Vec<JoinHandle<()>> = Vec::with_capacity(families.len() * 2);
    for ((index, Family { link, .. }), listener) in families.iter().enumerate().zip(listeners) {
        readers.push(spawn(link::receive_datagrams(
            link.socket.clone(),
            index,
            datagram_sender.clone(),
        )));
        readers.push(spawn(link::accept_streams(listener, stream_sender.clone())));
    }
    drop((datagram_sender, stream_sender));
    let outcome = run_loop(
        &endpoint,
        &mut responder,
        &mut datagrams,
        &mut streams,
        stop,
    )
    .await;
    link::stop_tasks(readers).await;
    outcome
}

async fn run_loop(
    endpoint: &Endpoint,
    responder: &mut Responder<'_>,
    datagrams: &mut mpsc::Receiver<io::Result<Datagram>>,
    streams: &mut mpsc::Receiver<io::Result<TcpStream>>,
    mut stop: impl FusedFuture + Unpin,
) -> io::Result<()> {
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
                let stream = stream?;
                if answering.len() < MAX_ANSWERING {
                    answering.push(metadata::answer(stream, endpoint));
                }
            }
            Event::Datagram(None) | Event::Stream(None) => {
                return Err(io::Error::other("a WS-Discovery socket reader stopped"));
            }
            Event::Answered => {}
            Event::Timer => responder.send_due().await,
        }
    }
}

/// Joins the WS-Discovery multicast group and formats `XAddrs` URLs for each
/// configured address family on `host`.
fn open_links(host: &Host, interface: &Interface, uuid: &str) -> io::Result<Vec<Family>> {
    let xaddrs = |addresses: Vec<String>| {
        addresses
            .iter()
            .map(|address| format!("http://{address}:{HTTP_PORT}/{uuid}"))
            .collect::<Vec<_>>()
            .join(" ")
    };
    let ipv4: Vec<String> = host.ipv4().map(|address| address.to_string()).collect();
    let ipv6: Vec<String> = host.ipv6().map(|address| format!("[{address}]")).collect();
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
