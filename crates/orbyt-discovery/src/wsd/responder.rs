//! The responder: the router as a target service, which says when it comes
//! and goes and answers those who look for it.

use std::{
    collections::VecDeque,
    io,
    net::SocketAddr,
    ops::Range,
    rc::Rc,
    time::{Duration, Instant, SystemTime},
};

use super::{
    Family,
    soap::{Endpoint, Kind, Request, Sequence},
};
use crate::{
    link::{Datagram, Outgoing},
    random,
    schedule::Schedule,
};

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

/// What announces the router on its links and answers for it.
#[derive(Debug)]
pub(super) struct Responder<'a> {
    endpoint: &'a Endpoint,
    families: &'a [Family],
    schedule: Schedule<Outgoing>,
    sequence: Sequence,
    seen: VecDeque<String>,
}

impl<'a> Responder<'a> {
    /// The responder for `endpoint` in `families`, at the start of a run.
    ///
    /// # Errors
    ///
    /// When there are no random bytes for the run's id.
    pub(super) fn new(endpoint: &'a Endpoint, families: &'a [Family]) -> io::Result<Self> {
        Ok(Self {
            endpoint,
            families,
            schedule: Schedule::default(),
            sequence: Sequence {
                instance: SystemTime::now()
                    .duration_since(SystemTime::UNIX_EPOCH)
                    .map_or(0, |since| since.as_secs()),
                id: random::uuid()?,
                number: 0,
            },
            seen: VecDeque::with_capacity(SEEN),
        })
    }

    /// When the next message is due.
    pub(super) fn next_due(&self) -> Option<Instant> {
        self.schedule.next_due()
    }

    /// The next message's id and place in the run.
    fn next_message(&mut self) -> io::Result<(String, Sequence)> {
        self.sequence.number += 1;
        Ok((random::uuid()?, self.sequence.clone()))
    }

    /// Multicasts a Hello in every family.
    ///
    /// # Errors
    ///
    /// When there are no random bytes for the messages' ids.
    pub(super) fn say_hello(&mut self) -> io::Result<()> {
        for (index, family) in self.families.iter().enumerate() {
            let (message_id, sequence) = self.next_message()?;
            let hello = self.endpoint.hello(&family.xaddrs, &message_id, &sequence);
            self.repeat(index, family.link.group, hello, MULTICAST_REPEAT);
        }
        log::info!(
            "announcing {} to Windows as urn:uuid:{}",
            self.endpoint.host,
            self.endpoint.uuid
        );
        Ok(())
    }

    /// Multicasts a Bye in every family.
    ///
    /// # Errors
    ///
    /// When there are no random bytes for the messages' ids.
    pub(super) async fn say_goodbye(&mut self) -> io::Result<()> {
        for Family { link, .. } in self.families {
            let (message_id, sequence) = self.next_message()?;
            let bye = self.endpoint.bye(&message_id, &sequence);
            link.send(link.group, bye.as_bytes()).await;
        }
        log::info!("said goodbye to Windows");
        Ok(())
    }

    /// Takes in a datagram: a probe or a resolve that is for the router is
    /// answered, once.
    ///
    /// # Errors
    ///
    /// When there are no random bytes for the answer's id.
    pub(super) fn receive(&mut self, datagram: &Datagram) -> io::Result<()> {
        let Some(family) = self.families.get(datagram.link) else {
            return Ok(());
        };
        let Some(request) = std::str::from_utf8(&datagram.bytes)
            .ok()
            .and_then(Request::read)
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
                self.endpoint
                    .probe_matches(&request, &message_id, &sequence)
            }
            Kind::Resolve { address } if is_endpoint(address, &self.endpoint.uuid) => {
                let (message_id, sequence) = self.next_message()?;
                self.endpoint
                    .resolve_matches(&request, &family.xaddrs, &message_id, &sequence)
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
    pub(super) async fn send_due(&mut self) {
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
