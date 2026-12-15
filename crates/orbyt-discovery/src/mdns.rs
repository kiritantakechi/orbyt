//! mDNS and DNS-SD (RFC 6762 and 6763), by which Finder finds the share:
//! the router's name as `<name>.local`, and its SMB service as
//! `<Name>._smb._tcp.local`. The responder probes its names before it takes
//! them, takes the next free one when another host has one, announces its
//! records, answers queries, and says goodbye when it stops.

mod dns;

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
    rc::Rc,
    time::{Duration, Instant},
};

use compio::{
    net::UdpSocket,
    runtime::{JoinHandle, spawn},
    time::sleep_until,
};
use futures_channel::{mpsc, oneshot};
use futures_util::{FutureExt, StreamExt, select_biased};

use self::dns::{Data, Message, Name, Question, Record, kind};
use crate::{
    host::Host,
    link::{self, Datagram},
    net::{self, Interface},
    random,
    schedule::Schedule,
    when,
};

/// mDNS's port.
const PORT: u16 = 5353;
/// mDNS's IPv4 group.
const GROUP_V4: Ipv4Addr = Ipv4Addr::new(224, 0, 0, 251);
/// mDNS's IPv6 group, link-local.
const GROUP_V6: Ipv6Addr = Ipv6Addr::new(0xff02, 0, 0, 0, 0, 0, 0, 0xfb);
/// The hop limit of every mDNS message (RFC 6762 §11).
const TTL: u32 = 255;
/// The port the share listens on.
const SMB_PORT: u16 = 445;

/// How long records of the host's name are kept (RFC 6762 §10): A, AAAA
/// and SRV.
const HOST_TTL: u32 = 120;
/// How long the other records are kept.
const OTHER_TTL: u32 = 4500;
/// The most a legacy unicast answer may give (RFC 6762 §6.7).
const LEGACY_TTL: u32 = 10;

/// How many probes go out, how far apart, before the names are taken.
const PROBES: u32 = 3;
const PROBE_INTERVAL: Duration = Duration::from_millis(250);
/// How many announcements go out, how far apart.
const ANNOUNCEMENTS: u32 = 2;
const ANNOUNCE_INTERVAL: Duration = Duration::from_secs(1);
/// How long an answer of shared records waits, so others' answers can
/// suppress it (RFC 6762 §6).
const SHARED_DELAY_MIN: Duration = Duration::from_millis(20);
const SHARED_DELAY_MAX: Duration = Duration::from_millis(120);
/// How soon a record is multicast again at the most (RFC 6762 §6).
const REPEAT_LIMIT: Duration = Duration::from_secs(1);
/// How many other names are tried before the responder gives up.
const MAX_RENAMES: u32 = 32;
/// How many datagrams wait for the loop.
const QUEUE: usize = 16;

/// One of the families the router is announced in.
#[derive(Debug)]
struct Link {
    socket: UdpSocket,
    group: SocketAddr,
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
    let mut links = Vec::new();
    if host.ipv4().next().is_some() {
        let group = SocketAddr::from((GROUP_V4, PORT));
        links.push(Link {
            socket: net::multicast_socket(interface, group, TTL)?,
            group,
        });
    }
    if host.ipv6().next().is_some() {
        let group = SocketAddr::from((GROUP_V6, PORT));
        links.push(Link {
            socket: net::multicast_socket(interface, group, TTL)?,
            group,
        });
    }
    let (datagram_sender, mut datagrams) = mpsc::channel(QUEUE);
    let mut readers: Vec<JoinHandle<()>> = Vec::new();
    for (index, link) in links.iter().enumerate() {
        readers.push(spawn(link::read_datagrams(
            link.socket.clone(),
            index,
            datagram_sender.clone(),
        )));
        // Answers to the probes, which ask for them unicast, and unicast
        // queries come to the address the multicast leaves from.
        readers.push(spawn(link::read_datagrams(
            net::unicast_socket(interface, link.group)?,
            index,
            datagram_sender.clone(),
        )));
    }
    drop(datagram_sender);
    let mut responder = Responder::new(host, &links);
    loop {
        let deadline = [responder.next_step, responder.schedule.next_due()]
            .into_iter()
            .flatten()
            .min();
        let woke = select_biased! {
            _ = stop => Woke::Stop,
            datagram = datagrams.next() => Woke::Datagram(datagram),
            () = when(deadline.is_some(), sleep_until(deadline.unwrap_or_else(Instant::now))).fuse() => Woke::Timer,
        };
        match woke {
            Woke::Stop => {
                responder.goodbye().await;
                return Ok(());
            }
            Woke::Datagram(Some(datagram)) => responder.receive(&datagram?),
            Woke::Datagram(None) => return Err(io::Error::other("a socket's reader stopped")),
            Woke::Timer => responder.tick().await?,
        }
    }
}

/// Where the responder is with its names.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Phase {
    /// Asking whether anyone has the names; this many probes went out.
    Probing(u32),
    /// The names are the responder's; this many announcements went out.
    Announcing(u32),
    /// Answering.
    Running,
}

/// One of the responder's records.
#[derive(Debug, Clone)]
struct Owned {
    record: Record,
    /// When it was last multicast.
    multicast: Option<Instant>,
}

/// The names the responder takes, and the records under them.
#[derive(Debug)]
struct Responder<'a> {
    host: &'a Host,
    links: &'a [Link],
    /// How many times the host's name, and the service's, were renamed.
    host_renames: u32,
    service_renames: u32,
    host_name: Name,
    instance_name: Name,
    records: Vec<Owned>,
    phase: Phase,
    next_step: Option<Instant>,
    schedule: Schedule<Outgoing>,
}

impl<'a> Responder<'a> {
    fn new(host: &'a Host, links: &'a [Link]) -> Self {
        let mut responder = Self {
            host,
            links,
            host_renames: 0,
            service_renames: 0,
            host_name: Name::new([]),
            instance_name: Name::new([]),
            records: Vec::new(),
            phase: Phase::Probing(0),
            next_step: None,
            schedule: Schedule::default(),
        };
        responder.name();
        responder
    }

    /// Takes the names the renames so far give, and starts probing them
    /// after a random delay of up to one interval (RFC 6762 §8.1).
    fn name(&mut self) {
        let local = Name::new(["local"]);
        let smb = Name::new(["_smb", "_tcp", "local"]);
        self.host_name = local.child(&host_label(&self.host.name, self.host_renames));
        self.instance_name = smb.child(&instance_label(&self.host.name, self.service_renames));
        let unique = |name: &Name, ttl, data| Owned {
            record: Record {
                name: name.clone(),
                flush: true,
                ttl,
                data,
            },
            multicast: None,
        };
        let shared = |name: Name, data| Owned {
            record: Record {
                name,
                flush: false,
                ttl: OTHER_TTL,
                data,
            },
            multicast: None,
        };
        self.records = self
            .host
            .addresses
            .iter()
            .map(|address| {
                let data = match address {
                    IpAddr::V4(address) => Data::A(*address),
                    IpAddr::V6(address) => Data::Aaaa(*address),
                };
                unique(&self.host_name, HOST_TTL, data)
            })
            .chain([
                unique(
                    &self.instance_name,
                    HOST_TTL,
                    Data::Srv {
                        target: self.host_name.clone(),
                        port: SMB_PORT,
                    },
                ),
                unique(&self.instance_name, OTHER_TTL, Data::Txt(Vec::new())),
                shared(smb.clone(), Data::Ptr(self.instance_name.clone())),
                shared(
                    Name::new(["_services", "_dns-sd", "_udp", "local"]),
                    Data::Ptr(smb),
                ),
            ])
            .collect();
        self.phase = Phase::Probing(0);
        self.next_step = Some(Instant::now() + random::delay(Duration::ZERO..PROBE_INTERVAL));
    }

    async fn tick(&mut self) -> io::Result<()> {
        let now = Instant::now();
        while let Some(outgoing) = self.schedule.pop_due(now) {
            if let Some(link) = self.links.get(outgoing.link) {
                send(link, outgoing.to, &outgoing.message).await;
            }
        }
        if self.next_step.is_none_or(|step| step > now) {
            return Ok(());
        }
        match self.phase {
            Phase::Probing(sent) if sent < PROBES => {
                self.multicast(&self.probe()).await;
                self.phase = Phase::Probing(sent + 1);
                self.next_step = Some(now + PROBE_INTERVAL);
            }
            Phase::Probing(_) | Phase::Announcing(_) => {
                let sent = match self.phase {
                    Phase::Announcing(sent) => sent,
                    Phase::Probing(_) | Phase::Running => 0,
                };
                if sent == 0 {
                    log::info!(
                        "announcing {} and {} to Apple devices",
                        self.host_name,
                        self.instance_name
                    );
                }
                self.records
                    .iter_mut()
                    .for_each(|owned| owned.multicast = Some(now));
                let all: Vec<usize> = (0..self.records.len()).collect();
                self.multicast(&self.response(&all, &[], None)).await;
                let sent = sent + 1;
                (self.phase, self.next_step) = if sent < ANNOUNCEMENTS {
                    (Phase::Announcing(sent), Some(now + ANNOUNCE_INTERVAL))
                } else {
                    (Phase::Running, None)
                };
            }
            Phase::Running => self.next_step = None,
        }
        if self.host_renames + self.service_renames > MAX_RENAMES {
            return Err(io::Error::other("every name tried is taken on the LAN"));
        }
        Ok(())
    }

    fn receive(&mut self, datagram: &Datagram) {
        let Ok(message) = Message::read(&datagram.bytes) else {
            return;
        };
        if message.is_response() {
            self.check_conflicts(&message);
        } else if !matches!(self.phase, Phase::Probing(_)) {
            self.answer(&message, datagram);
        }
    }

    /// Takes the next name when another host's response holds a record of
    /// one of the responder's unique names and types that the responder
    /// does not have (RFC 6762 §8.1 and §9).
    fn check_conflicts(&mut self, message: &Message) {
        let conflicts = |name: &Name| {
            message
                .answers
                .iter()
                .chain(&message.additionals)
                .any(|theirs| {
                    theirs.name == *name
                        && self.records.iter().any(|ours| {
                            ours.record.name == *name
                                && ours.record.data.kind() == theirs.data.kind()
                        })
                        && !self.records.iter().any(|ours| {
                            ours.record.name == *name && ours.record.data == theirs.data
                        })
                })
        };
        let host = conflicts(&self.host_name);
        let instance = conflicts(&self.instance_name);
        if host {
            log::warn!("another host on the LAN is {}", self.host_name);
            self.host_renames += 1;
        }
        if instance {
            log::warn!("another service on the LAN is {}", self.instance_name);
            self.service_renames += 1;
        }
        if host || instance {
            self.name();
        }
    }

    /// Answers `query`: unicast to a legacy resolver or a question that asks
    /// for it, multicast otherwise, leaving out what the asker knows.
    fn answer(&mut self, query: &Message, datagram: &Datagram) {
        let legacy = datagram.from.port() != PORT;
        let mut unicast = Vec::new();
        let mut multicast = Vec::new();
        for question in &query.questions {
            for (index, owned) in self.records.iter().enumerate() {
                if answers(question, &owned.record) && !known(query, &owned.record) {
                    let answers = if legacy || question.unicast {
                        &mut unicast
                    } else {
                        &mut multicast
                    };
                    if !answers.contains(&index) {
                        answers.push(index);
                    }
                }
            }
        }
        let now = Instant::now();
        if !unicast.is_empty() {
            let additionals = self.additionals(&unicast);
            let message = self.response(&unicast, &additionals, legacy.then_some(query));
            self.schedule_send(now, datagram.link, datagram.from, message);
        }
        multicast.retain(|&index| {
            self.records
                .get(index)
                .and_then(|owned| owned.multicast)
                .is_none_or(|last| now.duration_since(last) >= REPEAT_LIMIT)
        });
        if multicast.is_empty() {
            return;
        }
        let shared = multicast.iter().any(|&index| {
            self.records
                .get(index)
                .is_some_and(|owned| !owned.record.flush)
        });
        let at = if shared {
            now + random::delay(SHARED_DELAY_MIN..SHARED_DELAY_MAX)
        } else {
            now
        };
        for &index in &multicast {
            if let Some(owned) = self.records.get_mut(index) {
                owned.multicast = Some(at);
            }
        }
        let additionals = self.additionals(&multicast);
        let message = self.response(&multicast, &additionals, None);
        if let Some(link) = self.links.get(datagram.link) {
            self.schedule_send(at, datagram.link, link.group, message);
        }
    }

    /// The records that go with `answers` (RFC 6763 §12): a service's SRV,
    /// TXT and addresses with its PTR, the addresses with an SRV.
    fn additionals(&self, answers: &[usize]) -> Vec<usize> {
        let answered = |kind| {
            answers
                .iter()
                .filter_map(|&index| self.records.get(index))
                .any(|owned| owned.record.data.kind() == kind)
        };
        let points_to_instance = answers.iter().filter_map(|&index| self.records.get(index)).any(|owned| {
            matches!(&owned.record.data, Data::Ptr(target) if *target == self.instance_name)
        });
        let wants_service = points_to_instance;
        let wants_addresses = points_to_instance || answered(kind::SRV);
        self.records
            .iter()
            .enumerate()
            .filter(|(index, owned)| {
                !answers.contains(index)
                    && ((wants_service && owned.record.name == self.instance_name)
                        || (wants_addresses && owned.record.name == self.host_name))
            })
            .map(|(index, _)| index)
            .collect()
    }

    /// A response of `answers` and `additionals`; to a legacy resolver's
    /// `query`, with its id and question and short lifetimes.
    fn response(
        &self,
        answers: &[usize],
        additionals: &[usize],
        query: Option<&Message>,
    ) -> Vec<u8> {
        let records = |indices: &[usize]| {
            indices
                .iter()
                .filter_map(|&index| self.records.get(index))
                .map(|owned| match query {
                    Some(_) => Record {
                        flush: false,
                        ttl: owned.record.ttl.min(LEGACY_TTL),
                        ..owned.record.clone()
                    },
                    None => owned.record.clone(),
                })
                .collect()
        };
        Message {
            id: query.map_or(0, |query| query.id),
            flags: dns::RESPONSE,
            questions: query.map_or_else(Vec::new, |query| query.questions.clone()),
            answers: records(answers),
            authorities: Vec::new(),
            additionals: records(additionals),
        }
        .write()
    }

    /// A probe of the unique names, its proposed records in the authority
    /// section (RFC 6762 §8.1).
    fn probe(&self) -> Vec<u8> {
        let question = |name: &Name| Question {
            name: name.clone(),
            kind: kind::ANY,
            unicast: true,
        };
        Message {
            questions: vec![question(&self.host_name), question(&self.instance_name)],
            authorities: self
                .records
                .iter()
                .filter(|owned| owned.record.flush)
                .map(|owned| owned.record.clone())
                .collect(),
            ..Message::default()
        }
        .write()
    }

    fn schedule_send(&mut self, at: Instant, link: usize, to: SocketAddr, message: Vec<u8>) {
        let outgoing = Outgoing {
            link,
            to,
            message: message.into(),
        };
        if !self.schedule.add(at, outgoing) {
            log::debug!("too much to send: dropped an answer to {to}");
        }
    }

    async fn multicast(&self, message: &[u8]) {
        for link in self.links {
            send(link, link.group, message).await;
        }
    }

    /// Multicasts every record with a lifetime of 0, so caches drop them.
    async fn goodbye(&mut self) {
        if matches!(self.phase, Phase::Probing(_)) {
            return;
        }
        self.records
            .iter_mut()
            .for_each(|owned| owned.record.ttl = 0);
        let all: Vec<usize> = (0..self.records.len()).collect();
        self.multicast(&self.response(&all, &[], None)).await;
        log::info!("said goodbye to Apple devices");
    }
}

/// Whether `record` answers `question`.
fn answers(question: &Question, record: &Record) -> bool {
    question.name == record.name
        && (question.kind == kind::ANY || question.kind == record.data.kind())
}

/// Whether the asker of `query` knows `record` for at least half its life
/// (RFC 6762 §7.1).
fn known(query: &Message, record: &Record) -> bool {
    query.answers.iter().any(|known| {
        known.name == record.name && known.data == record.data && known.ttl >= record.ttl / 2
    })
}

/// The host's label after `renames` renames: `name`, `name-2`, `name-3`…
fn host_label(name: &str, renames: u32) -> String {
    if renames == 0 {
        return name.to_owned();
    }
    let suffix = format!("-{}", renames + 1);
    let base = name.get(..63 - suffix.len()).unwrap_or(name);
    format!("{base}{suffix}")
}

/// The service's label after `renames` renames: `Name`, `Name (2)`…
fn instance_label(name: &str, renames: u32) -> String {
    if renames == 0 {
        name.to_owned()
    } else {
        format!("{name} ({})", renames + 1)
    }
}

/// Sends `message` to `to`. A datagram that cannot go is lost, as UDP's are.
async fn send(link: &Link, to: SocketAddr, message: &[u8]) {
    let compio::BufResult(sent, _) = link.socket.send_to(message.to_vec(), to).await;
    if let Err(error) = sent {
        log::debug!("cannot send to {to}: {error}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renamed_labels_count_from_two() {
        assert_eq!(host_label("orbyt", 0), "orbyt");
        assert_eq!(host_label("orbyt", 1), "orbyt-2");
        assert_eq!(host_label(&"a".repeat(63), 1).len(), 63);
        assert_eq!(instance_label("Orbyt", 2), "Orbyt (3)");
    }

    #[test]
    fn question_of_any_type_is_answered() {
        let record = Record {
            name: Name::new(["orbyt", "local"]),
            flush: true,
            ttl: HOST_TTL,
            data: Data::A(Ipv4Addr::new(10, 0, 0, 1)),
        };
        let question = |kind| Question {
            name: Name::new(["ORBYT", "local"]),
            kind,
            unicast: false,
        };
        assert!(answers(&question(kind::ANY), &record));
        assert!(answers(&question(kind::A), &record));
        assert!(!answers(&question(kind::AAAA), &record));
    }

    #[test]
    fn answer_known_for_half_its_life_is_left_out() {
        let record = Record {
            name: Name::new(["_smb", "_tcp", "local"]),
            flush: false,
            ttl: OTHER_TTL,
            data: Data::Ptr(Name::new(["Orbyt", "_smb", "_tcp", "local"])),
        };
        let query = |ttl| Message {
            answers: vec![Record {
                ttl,
                ..record.clone()
            }],
            ..Message::default()
        };
        assert!(known(&query(OTHER_TTL / 2), &record));
        assert!(!known(&query(OTHER_TTL / 2 - 1), &record));
    }
}
