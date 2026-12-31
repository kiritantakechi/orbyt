//! mDNS responder state machine: probing, announcing, conflict resolution, and
//! query answering.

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

/// Number of probe queries and spacing before claiming candidate names.
const PROBES: u32 = 3;
const PROBE_INTERVAL: Duration = Duration::from_millis(250);
/// Number of gratuitous announcements and spacing after probing succeeds.
const ANNOUNCEMENTS: u32 = 2;
const ANNOUNCEMENT_INTERVAL: Duration = Duration::from_secs(1);
/// Random response jitter for shared records so peer answers can suppress
/// duplicates (RFC 6762 §6).
const SHARED_DELAY: Range<Duration> = Duration::from_millis(20)..Duration::from_millis(120);
/// Maximum rename attempts before pausing and restarting from the base name
/// (more conservative than RFC 6762 §8.1's 5 s pause after 15 conflicts).
const MAX_RENAMES: u32 = 14;
const TAKEN_PAUSE: Duration = Duration::from_mins(1);

/// Current lifecycle phase for the responder's candidate names.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Phase {
    /// Probing candidate names; holds the count of probes sent so far.
    Probing(u32),
    /// Names claimed; holds the count of announcements sent so far.
    Announcing(u32),
    /// Names announced and actively answering queries.
    Running,
}

/// Stateful mDNS/DNS-SD responder over the active multicast links.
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
    /// Creates a responder for `host` over `links`, scheduled to send its
    /// initial probe after random startup jitter.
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

    /// Returns the next timer deadline across scheduled responses and
    /// probe/announcement transitions.
    pub(super) fn next_due(&self) -> Option<Instant> {
        [self.next_step, self.schedule.next_due()]
            .into_iter()
            .flatten()
            .min()
    }

    /// Flushes due scheduled responses and advances probing/announcing state.
    pub(super) async fn catch_up(&mut self) {
        self.send_due().await;
        self.step().await;
    }

    /// Processes an inbound mDNS datagram.
    ///
    /// Ignores malformed packets and messages with non-zero `OPCODE` or `RCODE`
    /// (RFC 6762 §18.3, §18.11). Responses originating from port 5353 are
    /// checked for name conflicts (RFC 6762 §6), and queries are answered once
    /// probing has completed.
    pub(super) fn receive(&mut self, datagram: &Datagram) {
        let Ok(message) = Message::read(&datagram.bytes) else {
            return;
        };
        if !message.is_standard() {
            return;
        }
        if message.is_response() {
            if datagram.from.port() == PORT {
                self.contend(&message);
            }
        } else if !matches!(self.phase, Phase::Probing(_)) {
            self.answer(&message, datagram);
        }
    }

    /// Multicasts zero-TTL goodbye records if the names were already announced.
    pub(super) async fn say_goodbye(&self) {
        if matches!(self.phase, Phase::Probing(_)) {
            return;
        }
        self.multicast(&self.records.goodbye()).await;
        log::info!("said goodbye to Apple devices");
    }

    /// Transmits all scheduled outbound answers whose deadlines have passed.
    async fn send_due(&mut self) {
        let now = Instant::now();
        while let Some(outgoing) = self.schedule.pop_due(now) {
            if let Some(link) = self.links.get(outgoing.link) {
                link.send(outgoing.to, &outgoing.message).await;
            }
        }
    }

    /// Advances probing or announcing when `next_step` is reached.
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

    /// Multicasts a full announcement of all records and schedules the next
    /// announcement or transitions to [`Phase::Running`].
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

    /// Handles a peer mDNS response that may conflict with our unique records.
    ///
    /// If already running or announcing, re-enters probing on the current names
    /// to verify whether the peer still defends them (RFC 6762 §9). If a probe
    /// has already been sent (`Probing(1..)`), advances the conflicted name to
    /// the next suffix. Any pending scheduled answers for the unverified or old
    /// names are cleared so no response is sent while probing (RFC 6762 §8.1).
    fn contend(&mut self, response: &Message) {
        let taken = self.records.conflicts(response);
        if !taken.any() || self.phase == Phase::Probing(0) {
            return;
        }
        if matches!(self.phase, Phase::Probing(_)) {
            self.rename(taken);
        } else {
            log::warn!(
                "another host on the LAN claims {} or {}: probing again",
                self.records.host_name,
                self.records.instance_name
            );
            self.next_step = Some(first_probe());
        }
        self.schedule = Schedule::default();
        self.phase = Phase::Probing(0);
    }

    /// Increments the suffix counter for each conflicted name, wrapping back to
    /// the base name after [`TAKEN_PAUSE`] once [`MAX_RENAMES`] are exhausted.
    fn rename(&mut self, taken: Conflicts) {
        if taken.host {
            log::warn!("another host on the LAN uses {}", self.records.host_name);
            self.renames.host += 1;
        }
        if taken.instance {
            log::warn!(
                "another service on the LAN uses {}",
                self.records.instance_name
            );
            self.renames.instance += 1;
        }
        let first = first_probe();
        self.next_step = Some(
            if self.renames.host.max(self.renames.instance) > MAX_RENAMES {
                log::warn!("every candidate mDNS name is taken on the LAN: retrying in 1 minute");
                self.renames = Renames::default();
                first + TAKEN_PAUSE
            } else {
                first
            },
        );
        self.records = Records::new(self.host, self.renames);
    }

    /// Schedules unicast (for legacy resolvers or `QU` questions) and multicast
    /// answers for `query`.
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
        let multicast = self.records.repeatable(multicast, query, now);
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
            log::debug!("send queue full: dropped mDNS answer to {to}");
        }
    }

    async fn multicast(&self, message: &[u8]) {
        for link in self.links {
            link.send(link.group, message).await;
        }
    }
}

/// Computes the initial probe timestamp with 0–250 ms random jitter (RFC 6762 §8.1).
fn first_probe() -> Instant {
    Instant::now() + random::delay(Duration::ZERO..PROBE_INTERVAL)
}

#[cfg(test)]
mod tests {
    use std::net::{Ipv4Addr, SocketAddrV4};

    use super::*;
    use crate::mdns::dns::{Data, Name, Question, RESPONSE, Record, kind};

    fn host() -> Host {
        Host {
            interface: "br-lan".to_owned(),
            name: "Orbyt".to_owned().try_into().unwrap(),
            workgroup: "WORKGROUP".to_owned().try_into().unwrap(),
            addresses: vec![Ipv4Addr::new(10, 0, 0, 1).into()],
        }
    }

    fn claim_with_flags(name: &Name, port: u16, flags: u16) -> Datagram {
        let address = Ipv4Addr::new(10, 0, 0, 2);
        Datagram {
            link: 0,
            bytes: Message {
                flags,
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

    fn claim(name: &Name, port: u16) -> Datagram {
        claim_with_flags(name, port, RESPONSE)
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
        // Responses arriving before the first re-probe is sent do not trigger a rename.
        responder.receive(&claim(&name, PORT));
        assert_eq!(responder.records.host_name, name);
        responder.phase = Phase::Probing(1);
        responder.receive(&claim(&name, PORT));
        assert_eq!(responder.phase, Phase::Probing(0));
        assert_eq!(responder.records.host_name, Name::new(["orbyt-2", "local"]));
        assert_eq!(
            responder.records.instance_name,
            Name::new(["orbyt", "_smb", "_tcp", "local"])
        );
    }

    #[test]
    fn scheduled_answers_are_dropped_when_probing_resumes() {
        let host = host();
        let mut responder = Responder::new(&host, &[]);
        responder.phase = Phase::Running;
        let query = Datagram {
            link: 0,
            bytes: Message {
                questions: vec![Question {
                    name: responder.records.host_name.clone(),
                    kind: kind::A,
                    unicast: true,
                }],
                ..Message::default()
            }
            .write(),
            from: SocketAddrV4::new(Ipv4Addr::new(10, 0, 0, 3), PORT).into(),
        };
        responder.receive(&query);
        assert!(responder.schedule.next_due().is_some());

        let name = responder.records.host_name.clone();
        responder.receive(&claim(&name, PORT));
        assert_eq!(responder.phase, Phase::Probing(0));
        assert_eq!(responder.schedule.next_due(), None);
    }

    #[test]
    fn messages_with_nonzero_opcode_or_rcode_are_ignored() {
        let host = host();
        let mut responder = Responder::new(&host, &[]);
        let name = responder.records.host_name.clone();
        responder.phase = Phase::Running;
        // Non-zero OPCODE (status = 2 << 11) and non-zero RCODE (NXDOMAIN = 3).
        for flags in [RESPONSE | (2 << 11), RESPONSE | 3] {
            responder.receive(&claim_with_flags(&name, PORT, flags));
            assert_eq!(responder.phase, Phase::Running, "flags={flags:#x}");
        }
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
