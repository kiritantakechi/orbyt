//! The responder: which step its names are at, and what it sends when.

use std::{
    net::SocketAddr,
    ops::Range,
    time::{Duration, Instant},
};

use super::{
    PORT,
    dns::Message,
    records::{Conflicts, Records, Renames},
};
use crate::{
    host::Host,
    link::{Datagram, Link, Outgoing},
    random,
    schedule::Schedule,
};

/// How many probes go out, how far apart, before the names are taken.
const PROBES: u32 = 3;
const PROBE_INTERVAL: Duration = Duration::from_millis(250);
/// How many announcements go out, how far apart.
const ANNOUNCEMENTS: u32 = 2;
const ANNOUNCEMENT_INTERVAL: Duration = Duration::from_secs(1);
/// How long an answer of shared records waits, at random, so others'
/// answers can suppress it (RFC 6762 §6).
const SHARED_DELAY: Range<Duration> = Duration::from_millis(20)..Duration::from_millis(120);
/// How many other names are tried before the responder waits, and how long it
/// waits before it starts over (RFC 6762 §8.1 asks for less: 5 s after 15
/// conflicts).
const MAX_RENAMES: u32 = 14;
const TAKEN_PAUSE: Duration = Duration::from_mins(1);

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

/// What takes the router's names on its links and answers for them.
#[derive(Debug)]
pub(super) struct Responder<'a> {
    host: &'a Host,
    links: &'a [Link],
    renames: Renames,
    records: Records,
    phase: Phase,
    next_step: Option<Instant>,
    schedule: Schedule<Outgoing>,
}

impl<'a> Responder<'a> {
    /// The responder of `host`'s names on `links`, about to probe them.
    pub(super) fn new(host: &'a Host, links: &'a [Link]) -> Self {
        let renames = Renames::default();
        Self {
            host,
            links,
            renames,
            records: Records::new(host, renames),
            phase: Phase::Probing(0),
            next_step: Some(first_probe()),
            schedule: Schedule::default(),
        }
    }

    /// When the responder has something to do next, unless a datagram comes
    /// first.
    pub(super) fn next_due(&self) -> Option<Instant> {
        [self.next_step, self.schedule.next_due()]
            .into_iter()
            .flatten()
            .min()
    }

    /// Does what is due: sends the answers that waited, and takes the names'
    /// next step.
    pub(super) async fn catch_up(&mut self) {
        self.send_due().await;
        self.step().await;
    }

    /// Takes in a datagram: another host's response, which may take one of
    /// the names, or a query, which is answered once the names are taken. A
    /// response from another port than mDNS's is none (RFC 6762 §6).
    pub(super) fn receive(&mut self, datagram: &Datagram) {
        let Ok(message) = Message::read(&datagram.bytes) else {
            return;
        };
        if message.is_response() {
            if datagram.from.port() == PORT {
                self.contend(&message);
            }
        } else if !matches!(self.phase, Phase::Probing(_)) {
            self.answer(&message, datagram);
        }
    }

    /// Multicasts that the records are gone, if they were announced.
    pub(super) async fn say_goodbye(&self) {
        if matches!(self.phase, Phase::Probing(_)) {
            return;
        }
        self.multicast(&self.records.goodbye()).await;
        log::info!("said goodbye to Apple devices");
    }

    /// Sends the answers that are due.
    async fn send_due(&mut self) {
        let now = Instant::now();
        while let Some(outgoing) = self.schedule.pop_due(now) {
            if let Some(link) = self.links.get(outgoing.link) {
                link.send(outgoing.to, &outgoing.message).await;
            }
        }
    }

    /// Takes the names' next step when it is due: the next probe, or the
    /// next announcement.
    async fn step(&mut self) {
        let now = Instant::now();
        if self.next_step.is_none_or(|step| step > now) {
            return;
        }
        match self.phase {
            Phase::Probing(sent) if sent < PROBES => {
                self.multicast(&self.records.probe()).await;
                self.phase = Phase::Probing(sent + 1);
                self.next_step = Some(now + PROBE_INTERVAL);
            }
            Phase::Probing(_) => self.announce(now, 0).await,
            Phase::Announcing(sent) => self.announce(now, sent).await,
            Phase::Running => self.next_step = None,
        }
    }

    /// Multicasts every record, after `sent` announcements of them, and
    /// says when the next is due.
    async fn announce(&mut self, now: Instant, sent: u32) {
        if sent == 0 {
            log::info!(
                "announcing {} and {} to Apple devices",
                self.records.host_name,
                self.records.instance_name
            );
        }
        let all = self.records.all();
        self.records.note_multicast(&all, now);
        self.multicast(&self.records.response(&all)).await;
        let sent = sent + 1;
        (self.phase, self.next_step) = if sent < ANNOUNCEMENTS {
            (Phase::Announcing(sent), Some(now + ANNOUNCEMENT_INTERVAL))
        } else {
            (Phase::Running, None)
        };
    }

    /// Takes in a `response` that may show another host to have one of the
    /// names. A name in use is probed again: its other host may be gone, and
    /// defends it if not (RFC 6762 §9). A name being probed is left for the
    /// next one; what is not probed yet, the probe finds out.
    fn contend(&mut self, response: &Message) {
        let taken = self.records.conflicts(response);
        if !taken.any() || self.phase == Phase::Probing(0) {
            return;
        }
        if matches!(self.phase, Phase::Probing(_)) {
            self.rename(taken);
        } else {
            log::warn!(
                "another host on the LAN says it is {} or {}: probing again",
                self.records.host_name,
                self.records.instance_name
            );
            self.next_step = Some(first_probe());
        }
        self.phase = Phase::Probing(0);
    }

    /// Leaves the names that are `taken` for the next ones, which are probed
    /// next; once every other name is tried, the first ones after a while.
    fn rename(&mut self, taken: Conflicts) {
        if taken.host {
            log::warn!("another host on the LAN is {}", self.records.host_name);
            self.renames.host += 1;
        }
        if taken.instance {
            log::warn!(
                "another service on the LAN is {}",
                self.records.instance_name
            );
            self.renames.instance += 1;
        }
        let first = first_probe();
        self.next_step = Some(
            if self.renames.host.max(self.renames.instance) > MAX_RENAMES {
                log::warn!("every name tried is taken on the LAN: trying again in a minute");
                self.renames = Renames::default();
                first + TAKEN_PAUSE
            } else {
                first
            },
        );
        self.records = Records::new(self.host, self.renames);
    }

    /// Answers `query`: unicast to a legacy resolver or a question that asks
    /// for it, multicast otherwise.
    fn answer(&mut self, query: &Message, datagram: &Datagram) {
        let now = Instant::now();
        let is_legacy = datagram.from.port() != PORT;
        let unicast = self
            .records
            .answers(query, |question| is_legacy || question.unicast);
        if !unicast.is_empty() {
            let message = if is_legacy {
                self.records.legacy_response(&unicast, query)
            } else {
                self.records.response(&unicast)
            };
            self.schedule_send(now, datagram.link, datagram.from, message);
        }
        let multicast = self
            .records
            .answers(query, |question| !is_legacy && !question.unicast);
        let multicast = self.records.repeatable(multicast, now);
        if multicast.is_empty() {
            return;
        }
        let at = if self.records.is_any_shared(&multicast) {
            now + random::delay(SHARED_DELAY)
        } else {
            now
        };
        self.records.note_multicast(&multicast, at);
        if let Some(link) = self.links.get(datagram.link) {
            let message = self.records.response(&multicast);
            self.schedule_send(at, datagram.link, link.group, message);
        }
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
            link.send(link.group, message).await;
        }
    }
}

/// When names not probed yet are first probed: after a random delay of up to
/// one interval (RFC 6762 §8.1).
fn first_probe() -> Instant {
    Instant::now() + random::delay(Duration::ZERO..PROBE_INTERVAL)
}

#[cfg(test)]
mod tests {
    use std::net::{Ipv4Addr, SocketAddrV4};

    use super::*;
    use crate::mdns::dns::{Data, Name, RESPONSE, Record};

    fn host() -> Host {
        Host {
            interface: "br-lan".to_owned(),
            name: "Orbyt".to_owned().try_into().unwrap(),
            workgroup: "WORKGROUP".to_owned().try_into().unwrap(),
            addresses: vec![Ipv4Addr::new(10, 0, 0, 1).into()],
        }
    }

    /// The datagram from `port` by which another host says it is `name`.
    fn claim(name: &Name, port: u16) -> Datagram {
        let address = Ipv4Addr::new(10, 0, 0, 2);
        Datagram {
            link: 0,
            bytes: Message {
                flags: RESPONSE,
                answers: vec![Record {
                    name: name.clone(),
                    flush: true,
                    ttl: 120,
                    data: Data::A(address),
                }],
                ..Message::default()
            }
            .write(),
            from: SocketAddrV4::new(address, port).into(),
        }
    }

    #[test]
    fn a_name_in_use_is_left_once_another_host_defends_it() {
        let host = host();
        let mut responder = Responder::new(&host, &[]);
        let name = responder.records.host_name.clone();
        responder.phase = Phase::Running;
        responder.receive(&claim(&name, PORT));
        assert_eq!(responder.phase, Phase::Probing(0));
        assert_eq!(responder.records.host_name, name);
        // What comes before the probe is no answer to it.
        responder.receive(&claim(&name, PORT));
        assert_eq!(responder.records.host_name, name);
        responder.phase = Phase::Probing(1);
        responder.receive(&claim(&name, PORT));
        assert_eq!(responder.phase, Phase::Probing(0));
        assert_eq!(responder.records.host_name, Name::new(["orbyt-2", "local"]));
        // The service's name is the router's still.
        assert_eq!(
            responder.records.instance_name,
            Name::new(["orbyt", "_smb", "_tcp", "local"])
        );
    }

    #[test]
    fn a_response_from_another_port_is_ignored() {
        let host = host();
        let mut responder = Responder::new(&host, &[]);
        let name = responder.records.host_name.clone();
        for phase in [Phase::Probing(1), Phase::Running] {
            responder.phase = phase;
            responder.receive(&claim(&name, 40000));
            assert_eq!(responder.phase, phase);
        }
    }

    #[test]
    fn the_first_name_is_tried_again_once_every_name_is_taken() {
        let host = host();
        let mut responder = Responder::new(&host, &[]);
        let first = responder.records.host_name.clone();
        for _ in 0..=MAX_RENAMES {
            responder.phase = Phase::Probing(1);
            let name = responder.records.host_name.clone();
            responder.receive(&claim(&name, PORT));
            assert_ne!(responder.records.host_name, name);
        }
        assert_eq!(responder.records.host_name, first);
        assert!(responder.next_due().unwrap() >= Instant::now() + TAKEN_PAUSE / 2);
    }
}
