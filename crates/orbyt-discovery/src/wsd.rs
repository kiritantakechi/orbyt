//! WS-Discovery, by which Windows's Network folder finds computers: a Hello
//! when the router starts and a Bye when it stops, multicast; answers to
//! probes and resolves, unicast; and the metadata that names the router and
//! its workgroup, over HTTP.

mod metadata;
mod soap;

use std::{
    collections::VecDeque,
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
    rc::Rc,
    time::{Duration, Instant, SystemTime},
};

use compio::{
    net::{TcpStream, UdpSocket},
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::{mpsc, oneshot};
use futures_util::{FutureExt, StreamExt, select_biased, stream::FuturesUnordered};

use self::soap::{Endpoint, Kind, Sequence};
use crate::{
    host::Host,
    link::{self, Datagram},
    net::{self, Interface},
    random,
    schedule::Schedule,
    when,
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

/// How many times a multicast message goes (SOAP-over-UDP's
/// `MULTICAST_UDP_REPEAT`), and a unicast one.
const MULTICAST_REPEAT: u32 = 4;
const UNICAST_REPEAT: u32 = 2;
/// The first delay between repeats is random in this range, and doubles up
/// to [`UPPER_DELAY`].
const MIN_DELAY: Duration = Duration::from_millis(50);
const MAX_DELAY: Duration = Duration::from_millis(250);
const UPPER_DELAY: Duration = Duration::from_millis(500);

/// How many message ids are remembered, so a repeated request is answered
/// once.
const SEEN: usize = 64;
/// How many metadata requests are answered at once.
const MAX_ANSWERING: usize = 8;
/// How many datagrams or connections wait for the loop.
const QUEUE: usize = 16;

/// One of the families the router is announced in.
#[derive(Debug)]
struct Link {
    socket: UdpSocket,
    group: SocketAddr,
    /// Where the metadata of the router is, in this family.
    xaddrs: String,
}

/// A message to send.
#[derive(Debug)]
struct Outgoing {
    link: usize,
    to: SocketAddr,
    message: Rc<[u8]>,
}

/// What woke the loop.
#[derive(Debug)]
enum Woke {
    Stop,
    Datagram(Option<io::Result<Datagram>>),
    Stream(Option<io::Result<TcpStream>>),
    Answered,
    Due,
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
    let links = open_links(host, interface, &endpoint.uuid)?;
    let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE);
    let (stream_sender, mut streams) = mpsc::channel(QUEUE);
    let mut tasks: Vec<JoinHandle<()>> = Vec::new();
    for (index, link) in links.iter().enumerate() {
        tasks.push(spawn(link::read_datagrams(
            link.socket.clone(),
            index,
            datagram_sender.clone(),
        )));
        let family = match link.group.ip() {
            IpAddr::V4(_) => IpAddr::V4(Ipv4Addr::UNSPECIFIED),
            IpAddr::V6(_) => IpAddr::V6(Ipv6Addr::UNSPECIFIED),
        };
        tasks.push(spawn(link::accept(
            net::listener(interface, family, HTTP_PORT)?,
            stream_sender.clone(),
        )));
    }
    drop((datagram_sender, stream_sender));
    let mut target = Target {
        endpoint: &endpoint,
        links: &links,
        schedule: Schedule::default(),
        sequence: Sequence {
            instance: SystemTime::now()
                .duration_since(SystemTime::UNIX_EPOCH)
                .map_or(0, |since| since.as_secs()),
            id: random::uuid()?,
            number: 0,
        },
        seen: VecDeque::with_capacity(SEEN),
    };
    target.hello()?;
    log::info!(
        "announcing {} to Windows as urn:uuid:{}",
        endpoint.host,
        endpoint.uuid
    );
    let mut answering = FuturesUnordered::new();
    loop {
        let due = target.schedule.next_due();
        let woke = select_biased! {
            _ = stop => Woke::Stop,
            datagram = datagrams.next() => Woke::Datagram(datagram),
            stream = streams.next() => Woke::Stream(stream),
            () = answering.select_next_some() => Woke::Answered,
            () = when(due.is_some(), sleep_until(due.unwrap_or_else(Instant::now))).fuse() => Woke::Due,
        };
        match woke {
            Woke::Stop => return target.bye().await,
            Woke::Datagram(Some(datagram)) => target.receive(&datagram?)?,
            Woke::Stream(Some(stream)) => {
                if answering.len() < MAX_ANSWERING {
                    answering.push(metadata::answer(stream?, &endpoint));
                }
            }
            Woke::Datagram(None) | Woke::Stream(None) => {
                return Err(io::Error::other("a socket's reader stopped"));
            }
            Woke::Answered => {}
            Woke::Due => target.send_due().await,
        }
    }
}

fn open_links(host: &Host, interface: &Interface, uuid: &str) -> io::Result<Vec<Link>> {
    let xaddrs = |addresses: Vec<String>| {
        addresses
            .iter()
            .map(|address| format!("http://{address}:{HTTP_PORT}/{uuid}"))
            .collect::<Vec<_>>()
            .join(" ")
    };
    let mut links = Vec::new();
    let ipv4: Vec<String> = host.ipv4().map(|address| address.to_string()).collect();
    if !ipv4.is_empty() {
        let group = SocketAddr::from((GROUP_V4, PORT));
        links.push(Link {
            socket: net::multicast_socket(interface, group, TTL)?,
            group,
            xaddrs: xaddrs(ipv4),
        });
    }
    let ipv6: Vec<String> = host
        .ipv6()
        .filter(|address| !address.is_unicast_link_local())
        .map(|address| format!("[{address}]"))
        .collect();
    if !ipv6.is_empty() {
        let group = SocketAddr::from((GROUP_V6, PORT));
        links.push(Link {
            socket: net::multicast_socket(interface, group, TTL)?,
            group,
            xaddrs: xaddrs(ipv6),
        });
    }
    Ok(links)
}

/// The router as a target service.
#[derive(Debug)]
struct Target<'a> {
    endpoint: &'a Endpoint,
    links: &'a [Link],
    schedule: Schedule<Outgoing>,
    sequence: Sequence,
    seen: VecDeque<String>,
}

impl Target<'_> {
    /// The next message's id and place in the run.
    fn next_message(&mut self) -> io::Result<(String, Sequence)> {
        self.sequence.number += 1;
        Ok((random::uuid()?, self.sequence.clone()))
    }

    fn hello(&mut self) -> io::Result<()> {
        for (index, link) in self.links.iter().enumerate() {
            let (message_id, sequence) = self.next_message()?;
            let hello = soap::hello(self.endpoint, &link.xaddrs, &message_id, &sequence);
            self.repeat(index, link.group, hello, MULTICAST_REPEAT);
        }
        Ok(())
    }

    async fn bye(&mut self) -> io::Result<()> {
        for link in self.links {
            let (message_id, sequence) = self.next_message()?;
            let bye = soap::bye(self.endpoint, &message_id, &sequence);
            send(link, link.group, bye.as_bytes()).await;
        }
        log::info!("said goodbye to Windows");
        Ok(())
    }

    fn receive(&mut self, datagram: &Datagram) -> io::Result<()> {
        let Some(link) = self.links.get(datagram.socket) else {
            return Ok(());
        };
        let Some(request) = std::str::from_utf8(&datagram.bytes)
            .ok()
            .and_then(soap::read)
        else {
            return Ok(());
        };
        if self.seen.contains(&request.message_id) {
            return Ok(());
        }
        if self.seen.len() == SEEN {
            self.seen.pop_front();
        }
        self.seen.push_back(request.message_id.clone());
        let reply = match &request.kind {
            Kind::Probe { .. } if request.matches_the_router() => {
                let (message_id, sequence) = self.next_message()?;
                soap::probe_matches(self.endpoint, &request, &message_id, &sequence)
            }
            Kind::Resolve { address } if is_endpoint(address, &self.endpoint.uuid) => {
                let (message_id, sequence) = self.next_message()?;
                soap::resolve_matches(
                    self.endpoint,
                    &request,
                    &link.xaddrs,
                    &message_id,
                    &sequence,
                )
            }
            Kind::Probe { .. } | Kind::Resolve { .. } | Kind::Get => return Ok(()),
        };
        log::debug!("answering {:?} from {}", request.kind, datagram.from);
        self.repeat(datagram.socket, datagram.from, reply, UNICAST_REPEAT);
        Ok(())
    }

    /// Schedules `message` to `to` `times` times, SOAP-over-UDP's way: at
    /// once, then after a random delay that doubles each time.
    fn repeat(&mut self, link: usize, to: SocketAddr, message: String, times: u32) {
        let message: Rc<[u8]> = message.into_bytes().into();
        let mut at = Instant::now();
        let mut delay = random::delay(MIN_DELAY..MAX_DELAY);
        for _ in 0..times {
            let taken = self.schedule.add(
                at,
                Outgoing {
                    link,
                    to,
                    message: Rc::clone(&message),
                },
            );
            if !taken {
                log::debug!("too much to send: dropped a message to {to}");
                return;
            }
            at += delay;
            delay = (delay * 2).min(UPPER_DELAY);
        }
    }

    async fn send_due(&mut self) {
        let now = Instant::now();
        while let Some(outgoing) = self.schedule.pop_due(now) {
            if let Some(link) = self.links.get(outgoing.link) {
                send(link, outgoing.to, &outgoing.message).await;
            }
        }
    }
}

/// Sends `message` to `to`. A datagram that cannot go is lost, as UDP's are.
async fn send(link: &Link, to: SocketAddr, message: &[u8]) {
    let compio::BufResult(sent, _) = link.socket.send_to(message.to_vec(), to).await;
    if let Err(error) = sent {
        log::debug!("cannot send to {to}: {error}");
    }
}

/// Whether `address` names the endpoint `uuid`, in any case.
fn is_endpoint(address: &str, uuid: &str) -> bool {
    address
        .strip_prefix("urn:uuid:")
        .is_some_and(|address| address.eq_ignore_ascii_case(uuid))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn endpoint_address_matches_in_any_case() {
        assert!(is_endpoint("urn:uuid:ABCD", "abcd"));
        assert!(!is_endpoint("abcd", "abcd"));
        assert!(!is_endpoint("urn:uuid:abce", "abcd"));
    }
}
