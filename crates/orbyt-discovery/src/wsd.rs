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
        let accepting = answering.len() < MAX_ANSWERING;
        let event = select_biased! {
            _ = stop => Event::Stop,
            () = answering.select_next_some() => Event::Answered,
            () = responder.next_due().map(sleep_until).or_pending().fuse() => Event::Timer,
            datagram = datagrams.next() => Event::Datagram(datagram),
            stream = accepting.then_some(streams.next()).or_pending().fuse() => Event::Stream(stream),
        };
        match event {
            Event::Stop => return responder.say_goodbye().await,
            Event::Datagram(Some(datagram)) => responder.receive(&datagram?)?,
            Event::Stream(Some(stream)) => answering.push(metadata::answer(stream?, endpoint)),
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

#[cfg(test)]
mod tests {
    use compio::{
        BufResult,
        io::{AsyncReadExt, AsyncWriteExt},
        runtime::Runtime,
    };
    use futures_channel::oneshot;

    use super::*;
    use crate::host::{HostName, Workgroup};

    #[test]
    fn queued_streams_beyond_max_answering_wait_for_free_slots_instead_of_dropping() {
        let runtime = Runtime::new().unwrap();
        runtime.block_on(async {
            let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
            let addr = listener.local_addr().unwrap();
            let endpoint = Endpoint {
                uuid: "00000000-0000-8000-8000-000000000001".to_owned(),
                host: HostName::try_from("orbyt".to_owned()).unwrap(),
                workgroup: Workgroup::try_from("WORKGROUP".to_owned()).unwrap(),
            };
            let (_datagram_sender, mut datagrams) = mpsc::channel(QUEUE_CAPACITY);
            let (mut stream_sender, mut streams) = mpsc::channel(QUEUE_CAPACITY);

            let total = MAX_ANSWERING + 4;
            let mut clients = Vec::with_capacity(total);
            for _ in 0..total {
                let mut client = TcpStream::connect(addr).await.unwrap();
                let (accepted, _) = listener.accept().await.unwrap();
                let BufResult(written, _) = client
                    .write_all(b"POST /unknown HTTP/1.1\r\nContent-Length: 0\r\n\r\n".as_slice())
                    .await;
                written.unwrap();
                stream_sender.try_send(Ok(accepted)).unwrap();
                clients.push(client);
            }

            let (stop_sender, stop_receiver) = oneshot::channel::<()>();
            let server = spawn(async move {
                let mut responder = Responder::new(&endpoint, &[]).unwrap();
                run_loop(
                    &endpoint,
                    &mut responder,
                    &mut datagrams,
                    &mut streams,
                    stop_receiver.fuse(),
                )
                .await
            });

            for mut client in clients {
                let BufResult(read, response) = client.read_to_end(Vec::new()).await;
                read.unwrap();
                assert!(
                    response.starts_with(b"HTTP/1.1 404 Not Found\r\n"),
                    "unexpected response: {:?}",
                    String::from_utf8_lossy(&response)
                );
            }

            let _ = stop_sender.send(());
            server.await.unwrap().unwrap();
            drop(stream_sender);
        });
    }
}
