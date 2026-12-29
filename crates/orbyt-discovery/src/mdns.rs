//! mDNS and DNS-SD responder (RFC 6762 and RFC 6763) advertising `<name>.local`
//! and `<Name>._smb._tcp.local` to Apple devices.
//!
//! Probes candidate names before claiming them, renames on conflict, multicasts
//! announcements, answers multicast and legacy unicast queries, and sends
//! zero-TTL goodbye records on shutdown.

mod dns;
mod records;
mod responder;

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
};

use compio::{
    net::UdpSocket,
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::mpsc;
use futures_util::{FutureExt, StreamExt, future::FusedFuture, select_biased};
use orbyt_daemon::OptionFutureExt as _;

use self::responder::Responder;
use crate::{
    host::Host,
    link::{self, Datagram, Link},
    net::{self, Interface},
};

/// Standard mDNS UDP port.
const PORT: u16 = 5353;
/// Link-local IPv4 mDNS multicast group.
const GROUP_V4: Ipv4Addr = Ipv4Addr::new(224, 0, 0, 251);
/// Link-local IPv6 mDNS multicast group.
const GROUP_V6: Ipv6Addr = Ipv6Addr::new(0xff02, 0, 0, 0, 0, 0, 0, 0xfb);
/// Required hop limit for mDNS packets (RFC 6762 §11).
const TTL: u32 = 255;
/// Capacity of the inbound datagram channel feeding the responder loop.
const QUEUE_CAPACITY: usize = 16;

/// Event waking the mDNS responder loop.
#[derive(Debug)]
enum Event {
    Stop,
    Datagram(Option<io::Result<Datagram>>),
    Timer,
}

/// Announces `host` via mDNS on `interface` until `stop` resolves, then sends
/// goodbye records and cancels all reader tasks before returning.
///
/// # Errors
///
/// Returns an [`io::Error`] if a socket cannot be opened or a socket read fails.
pub(crate) async fn serve(
    host: &Host,
    interface: &Interface,
    stop: impl FusedFuture + Unpin,
) -> io::Result<()> {
    let links = open_links(host, interface)?;
    // Open every unicast socket before spawning background tasks so partial
    // initialization failures leave no running tasks behind.
    let unicast_sockets = links
        .iter()
        .map(|link| net::unicast_socket(interface, link.group))
        .collect::<io::Result<Vec<UdpSocket>>>()?;
    let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE_CAPACITY);
    let mut readers: Vec<JoinHandle<()>> = Vec::with_capacity(links.len() * 2);
    for ((index, link), unicast) in links.iter().enumerate().zip(unicast_sockets) {
        readers.push(spawn(link::receive_datagrams(
            link.socket.clone(),
            index,
            datagram_sender.clone(),
        )));
        // Unicast probe responses (QU) and legacy unicast queries arrive on
        // the interface address from which multicast packets originate.
        readers.push(spawn(link::receive_datagrams(
            unicast,
            index,
            datagram_sender.clone(),
        )));
    }
    drop(datagram_sender);
    let mut responder = Responder::new(host, &links);
    let outcome = run_loop(&mut responder, &mut datagrams, stop).await;
    link::stop_tasks(readers).await;
    outcome
}

async fn run_loop(
    responder: &mut Responder<'_>,
    datagrams: &mut mpsc::Receiver<io::Result<Datagram>>,
    mut stop: impl FusedFuture + Unpin,
) -> io::Result<()> {
    loop {
        let event = select_biased! {
            _ = stop => Event::Stop,
            () = responder.next_due().map(sleep_until).or_pending().fuse() => Event::Timer,
            datagram = datagrams.next() => Event::Datagram(datagram),
        };
        match event {
            Event::Stop => {
                responder.say_goodbye().await;
                return Ok(());
            }
            Event::Datagram(Some(datagram)) => responder.receive(&datagram?),
            Event::Datagram(None) => return Err(io::Error::other("an mDNS socket reader stopped")),
            Event::Timer => responder.catch_up().await,
        }
    }
}

/// Joins the mDNS multicast group in each address family configured on `host`.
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

#[cfg(test)]
mod tests {
    use std::future;

    use compio::runtime::Runtime;

    use super::*;
    use crate::host::{HostName, Workgroup};

    #[test]
    fn due_timer_fires_ahead_of_ready_datagram_queue() {
        let runtime = Runtime::new().unwrap();
        runtime.block_on(async {
            let host = Host {
                interface: "lo".to_owned(),
                name: HostName::try_from("orbyt".to_owned()).unwrap(),
                workgroup: Workgroup::try_from("WORKGROUP".to_owned()).unwrap(),
                addresses: vec![IpAddr::V4(Ipv4Addr::LOCALHOST)],
            };
            let mut responder = Responder::new(&host, &[]);
            let initial_due = responder.next_due().unwrap();
            sleep_until(initial_due).await;

            let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE_CAPACITY);
            drop(datagram_sender);

            let outcome = run_loop(
                &mut responder,
                &mut datagrams,
                future::pending::<()>().fuse(),
            )
            .await;
            assert!(outcome.is_err());
            assert!(responder.next_due().unwrap() > initial_due);
        });
    }
}
