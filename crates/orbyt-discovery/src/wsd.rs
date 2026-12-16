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
    ops::Range,
    rc::Rc,
    time::{Duration, Instant, SystemTime},
};

use compio::{
    net::TcpStream,
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::{mpsc, oneshot};
use futures_util::{FutureExt, StreamExt, select_biased, stream::FuturesUnordered};
use orbyt_daemon::OptionFutureExt as _;

use self::soap::{Endpoint, Kind, Sequence};
use crate::{
    host::Host,
    link::{self, Datagram, Link, Outgoing},
    net::{self, Interface},
    random,
    schedule::Schedule,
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
/// The first delay between repeats is random in this range
/// (`UDP_MIN_DELAY` to `UDP_MAX_DELAY`), and doubles up to [`UPPER_DELAY`]
/// (`UDP_UPPER_DELAY`).
const FIRST_DELAY: Range<Duration> = Duration::from_millis(50)..Duration::from_millis(250);
const UPPER_DELAY: Duration = Duration::from_millis(500);

/// How many message ids are remembered, so a repeated request is answered
/// once.
const SEEN: usize = 64;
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
    let mut target = Target {
        endpoint: &endpoint,
        families: &families,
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
        let event = select_biased! {
            _ = stop => Event::Stop,
            datagram = datagrams.next() => Event::Datagram(datagram),
            stream = streams.next() => Event::Stream(stream),
            () = answering.select_next_some() => Event::Answered,
            () = due.map(sleep_until).or_pending().fuse() => Event::Timer,
        };
        match event {
            Event::Stop => return target.bye().await,
            Event::Datagram(Some(datagram)) => target.receive(&datagram?)?,
            Event::Stream(Some(stream)) => {
                if answering.len() < MAX_ANSWERING {
                    answering.push(metadata::answer(stream?, &endpoint));
                }
            }
            Event::Datagram(None) | Event::Stream(None) => {
                return Err(io::Error::other("a socket's reader stopped"));
            }
            Event::Answered => {}
            Event::Timer => target.send_due().await,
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

/// The router as a target service.
#[derive(Debug)]
struct Target<'a> {
    endpoint: &'a Endpoint,
    families: &'a [Family],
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
        for (index, family) in self.families.iter().enumerate() {
            let (message_id, sequence) = self.next_message()?;
            let hello = soap::hello(self.endpoint, &family.xaddrs, &message_id, &sequence);
            self.repeat(index, family.link.group, hello, MULTICAST_REPEAT);
        }
        Ok(())
    }

    async fn bye(&mut self) -> io::Result<()> {
        for Family { link, .. } in self.families {
            let (message_id, sequence) = self.next_message()?;
            let bye = soap::bye(self.endpoint, &message_id, &sequence);
            link.send(link.group, bye.as_bytes()).await;
        }
        log::info!("said goodbye to Windows");
        Ok(())
    }

    fn receive(&mut self, datagram: &Datagram) -> io::Result<()> {
        let Some(family) = self.families.get(datagram.link) else {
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
                    &family.xaddrs,
                    &message_id,
                    &sequence,
                )
            }
            Kind::Probe { .. } | Kind::Resolve { .. } | Kind::Get => return Ok(()),
        };
        log::debug!("answering {:?} from {}", request.kind, datagram.from);
        self.repeat(datagram.link, datagram.from, reply, UNICAST_REPEAT);
        Ok(())
    }

    /// Schedules `message` to `to` `times` times, SOAP-over-UDP's way: at
    /// once, then after a random delay that doubles each time.
    fn repeat(&mut self, link: usize, to: SocketAddr, message: String, times: u32) {
        let message: Rc<[u8]> = message.into_bytes().into();
        let mut at = Instant::now();
        let mut delay = random::delay(FIRST_DELAY);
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

    /// Sends the messages and repeats that are due.
    async fn send_due(&mut self) {
        let now = Instant::now();
        while let Some(outgoing) = self.schedule.pop_due(now) {
            if let Some(Family { link, .. }) = self.families.get(outgoing.link) {
                link.send(outgoing.to, &outgoing.message).await;
            }
        }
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
