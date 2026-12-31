//! Owned mDNS/DNS-SD resource records, conflict detection, and DNS message
//! assembly.

use std::{
    net::IpAddr,
    time::{Duration, Instant},
};

use super::dns::{self, Data, Label, Message, Name, Question, Record, kind};
use crate::host::Host;

/// TCP port on which `ksmbd` serves SMB shares.
const SMB_PORT: u16 = 445;
/// TTL in seconds for host-identifying records (`A`, `AAAA`, `SRV`; RFC 6762 §10).
const HOST_TTL: u32 = 120;
/// TTL in seconds for `PTR` and `TXT` DNS-SD records.
const OTHER_TTL: u32 = 4500;
/// Maximum TTL in seconds permitted in legacy unicast answers (RFC 6762 §6.7).
const LEGACY_TTL: u32 = 10;
/// Minimum interval between consecutive multicast transmissions of the same
/// record (RFC 6762 §6).
const REPEAT_LIMIT: Duration = Duration::from_secs(1);
/// The same in answer to a probe, whose sender takes the name after three of
/// them, 250 ms apart, if nobody defends it (RFC 6762 §6).
const PROBE_REPEAT_LIMIT: Duration = Duration::from_millis(250);

/// Count of conflict-driven renames applied independently to the host label
/// and DNS-SD service instance label.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub(super) struct Renames {
    pub(super) host: u32,
    pub(super) instance: u32,
}

/// Flags indicating which unique names conflicted with a peer response.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Conflicts {
    pub(super) host: bool,
    pub(super) instance: bool,
}

impl Conflicts {
    /// Returns `true` if either the host name or service instance name conflicts.
    pub(super) fn any(self) -> bool {
        self.host || self.instance
    }
}

/// Resource record set published by the responder for its current candidate names.
#[derive(Debug)]
pub(super) struct Records {
    /// Host domain name (`<name>.local`).
    pub(super) host_name: Name,
    /// DNS-SD service instance name (`<Name>._smb._tcp.local`).
    pub(super) instance_name: Name,
    owned: Vec<Owned>,
}

/// Single owned resource record paired with its last multicast timestamp.
#[derive(Debug, Clone)]
struct Owned {
    record: Record,
    multicast: Option<Instant>,
}

/// Indices into `Records::owned`.
type Chosen = Vec<usize>;

impl Records {
    /// Builds the record set for `host` after applying `renames`.
    pub(super) fn new(host: &Host, renames: Renames) -> Self {
        let smb = Name::new(["_smb", "_tcp", "local"]);
        let name = host.name.as_str();
        let host_name = Name::new(["local"]).child(host_label(name, renames.host));
        let instance_name = smb.child(instance_label(name, renames.instance));
        let addresses = host.addresses.iter().map(|address| {
            let data = match address {
                IpAddr::V4(address) => Data::A(*address),
                IpAddr::V6(address) => Data::Aaaa(*address),
            };
            unique(&host_name, HOST_TTL, data)
        });
        let service = Data::Srv {
            priority: 0,
            weight: 0,
            port: SMB_PORT,
            target: host_name.clone(),
        };
        // RFC 6763 §6.1: an empty DNS-SD TXT record contains a single zero-length string.
        let nothing = Data::Txt(vec![Vec::new()]);
        let services = Name::new(["_services", "_dns-sd", "_udp", "local"]);
        let owned = addresses
            .chain([
                unique(&instance_name, HOST_TTL, service),
                unique(&instance_name, OTHER_TTL, nothing),
                shared(&smb, Data::Ptr(instance_name.clone())),
                shared(&services, Data::Ptr(smb.clone())),
            ])
            .map(|record| Owned {
                record,
                multicast: None,
            })
            .collect();
        Self {
            host_name,
            instance_name,
            owned,
        }
    }

    /// Returns the indices of all owned records.
    pub(super) fn all(&self) -> Chosen {
        (0..self.owned.len()).collect()
    }

    /// Selects records answering `query` questions that satisfy `select_question`,
    /// excluding records suppressed by known-answer lists (RFC 6762 §7.1).
    pub(super) fn answers(
        &self,
        query: &Message,
        select_question: impl Fn(&Question) -> bool,
    ) -> Chosen {
        self.choose(|_, record| {
            !is_known(query, record)
                && query
                    .questions
                    .iter()
                    .any(|question| select_question(question) && is_answer(question, record))
        })
    }

    /// Filters `chosen` down to records last multicast long enough before `now`
    /// to answer `query` with.
    pub(super) fn repeatable(&self, chosen: Chosen, query: &Message, now: Instant) -> Chosen {
        let limit = if query.is_probe() {
            PROBE_REPEAT_LIMIT
        } else {
            REPEAT_LIMIT
        };
        chosen
            .into_iter()
            .filter(|&index| {
                self.owned
                    .get(index)
                    .and_then(|owned| owned.multicast)
                    .is_none_or(|last| now.saturating_duration_since(last) >= limit)
            })
            .collect()
    }

    /// Returns `true` if any record in `chosen` is a shared record (`flush == false`).
    pub(super) fn is_any_shared(&self, chosen: &[usize]) -> bool {
        self.at(chosen).any(|record| !record.flush)
    }

    /// Records `at` as the multicast timestamp for every record in `chosen`.
    pub(super) fn note_multicast(&mut self, chosen: &[usize], at: Instant) {
        for &index in chosen {
            if let Some(owned) = self.owned.get_mut(index) {
                owned.multicast = Some(at);
            }
        }
    }

    /// Checks whether `response` contains non-goodbye records on our unique
    /// names whose type matches one of ours while carrying different data
    /// (RFC 6762 §8.1, §9).
    pub(super) fn conflicts(&self, response: &Message) -> Conflicts {
        let is_taken = |name: &Name| {
            let ours = || self.records().filter(|record| record.name == *name);
            response
                .answers
                .iter()
                .chain(&response.additionals)
                .filter(|theirs| theirs.name == *name && theirs.ttl > 0)
                .any(|theirs| {
                    ours().any(|record| record.data.kind() == theirs.data.kind())
                        && !ours().any(|record| record.data == theirs.data)
                })
        };
        Conflicts {
            host: is_taken(&self.host_name),
            instance: is_taken(&self.instance_name),
        }
    }

    /// Encodes a probe query for both unique names with our proposed unique
    /// records in the authority section (RFC 6762 §8.1).
    pub(super) fn probe(&self) -> Vec<u8> {
        let question = |name: &Name| Question {
            name: name.clone(),
            kind: kind::ANY,
            unicast: true,
        };
        Message {
            questions: vec![question(&self.host_name), question(&self.instance_name)],
            authorities: self
                .records()
                .filter(|record| record.flush)
                .cloned()
                .collect(),
            ..Message::default()
        }
        .write()
    }

    /// Encodes a standard mDNS response carrying `chosen` and their DNS-SD
    /// additional records.
    pub(super) fn response(&self, chosen: &[usize]) -> Vec<u8> {
        self.reply(chosen, Message::default(), Record::clone)
    }

    /// Encodes a legacy unicast DNS response echoing `query`'s ID and
    /// questions, clearing cache-flush bits, and capping TTLs at [`LEGACY_TTL`].
    pub(super) fn legacy_response(&self, chosen: &[usize], query: &Message) -> Vec<u8> {
        let echoed = Message {
            id: query.id,
            questions: query.questions.clone(),
            ..Message::default()
        };
        self.reply(chosen, echoed, |record| Record {
            flush: false,
            ttl: record.ttl.min(LEGACY_TTL),
            ..record.clone()
        })
    }

    /// Encodes a goodbye announcement setting every owned record's TTL to 0.
    pub(super) fn goodbye(&self) -> Vec<u8> {
        self.reply(&self.all(), Message::default(), |record| Record {
            ttl: 0,
            ..record.clone()
        })
    }

    fn reply(
        &self,
        chosen: &[usize],
        message: Message,
        written: impl Fn(&Record) -> Record,
    ) -> Vec<u8> {
        Message {
            flags: dns::RESPONSE,
            answers: self.at(chosen).map(&written).collect(),
            additionals: self.at(&self.additionals(chosen)).map(&written).collect(),
            ..message
        }
        .write()
    }

    /// Selects companion records recommended by RFC 6763 §12 (`SRV`, `TXT`, and
    /// address records alongside a `PTR`; address records alongside an `SRV`).
    fn additionals(&self, answers: &[usize]) -> Chosen {
        let is_instance_found = self.at(answers).any(
            |record| matches!(&record.data, Data::Ptr(target) if *target == self.instance_name),
        );
        let is_host_found = is_instance_found
            || self
                .at(answers)
                .any(|record| record.data.kind() == kind::SRV);
        self.choose(|index, record| {
            !answers.contains(&index)
                && ((is_instance_found && record.name == self.instance_name)
                    || (is_host_found && record.name == self.host_name))
        })
    }

    fn records(&self) -> impl Iterator<Item = &Record> {
        self.owned.iter().map(|owned| &owned.record)
    }

    fn at(&self, chosen: &[usize]) -> impl Iterator<Item = &Record> {
        chosen
            .iter()
            .filter_map(|&index| self.owned.get(index))
            .map(|owned| &owned.record)
    }

    fn choose(&self, is_wanted: impl Fn(usize, &Record) -> bool) -> Chosen {
        self.records()
            .enumerate()
            .filter(|(index, record)| is_wanted(*index, record))
            .map(|(index, _)| index)
            .collect()
    }
}

fn unique(name: &Name, ttl: u32, data: Data) -> Record {
    Record {
        name: name.clone(),
        flush: true,
        ttl,
        data,
    }
}

fn shared(name: &Name, data: Data) -> Record {
    Record {
        name: name.clone(),
        flush: false,
        ttl: OTHER_TTL,
        data,
    }
}

fn is_answer(question: &Question, record: &Record) -> bool {
    question.name == record.name
        && (question.kind == kind::ANY || question.kind == record.data.kind())
}

/// Returns `true` if `query` already lists `record` with at least half our TTL
/// remaining (RFC 6762 §7.1).
fn is_known(query: &Message, record: &Record) -> bool {
    query.answers.iter().any(|known| {
        known.name == record.name && known.data == record.data && known.ttl >= record.ttl / 2
    })
}

/// Formats the host label after `renames` collisions (`name`, `name-2`, `name-3`, …).
fn host_label(name: &str, renames: u32) -> Label {
    match renames {
        0 => Label::new(name, ""),
        _ => Label::new(name, &format!("-{}", renames + 1)),
    }
}

/// Formats the DNS-SD instance label after `renames` collisions (`Name`, `Name (2)`, …).
fn instance_label(name: &str, renames: u32) -> Label {
    match renames {
        0 => Label::new(name, ""),
        _ => Label::new(name, &format!(" ({})", renames + 1)),
    }
}

#[cfg(test)]
mod tests {
    use std::net::Ipv4Addr;

    use super::*;

    const ADDRESS: Ipv4Addr = Ipv4Addr::new(10, 0, 0, 1);

    fn records() -> Records {
        let host = Host {
            interface: "br-lan".to_owned(),
            name: "Orbyt".to_owned().try_into().unwrap(),
            workgroup: "WORKGROUP".to_owned().try_into().unwrap(),
            addresses: vec![ADDRESS.into()],
        };
        Records::new(&host, Renames::default())
    }

    fn query(name: &Name, kind: u16) -> Message {
        Message {
            questions: vec![Question {
                name: name.clone(),
                kind,
                unicast: false,
            }],
            ..Message::default()
        }
    }

    fn kinds(message: &[u8]) -> [Vec<u16>; 2] {
        let message = Message::read(message).unwrap();
        [message.answers, message.additionals]
            .map(|records| records.iter().map(|record| record.data.kind()).collect())
    }

    #[test]
    fn renamed_labels_count_from_two() {
        let label = |text| Label::new(text, "");
        assert_eq!(host_label("orbyt", 0), label("orbyt"));
        assert_eq!(host_label("orbyt", 1), label("orbyt-2"));
        assert_eq!(instance_label("Orbyt", 0), label("Orbyt"));
        assert_eq!(instance_label("Orbyt", 2), label("Orbyt (3)"));
    }

    #[test]
    fn a_service_brings_its_records_along() {
        let records = records();
        let smb = Name::new(["_smb", "_tcp", "local"]);
        let answers = records.answers(&query(&smb, kind::PTR), |_| true);
        assert!(records.is_any_shared(&answers));
        assert_eq!(
            kinds(&records.response(&answers)),
            [vec![kind::PTR], vec![kind::A, kind::SRV, kind::TXT]]
        );
        let answers = records.answers(&query(&records.instance_name, kind::SRV), |_| true);
        assert!(!records.is_any_shared(&answers));
        assert_eq!(
            kinds(&records.response(&answers)),
            [vec![kind::SRV], vec![kind::A]]
        );
    }

    #[test]
    fn names_match_in_any_case_and_type_any() {
        let records = records();
        let name = Name::new(["ORBYT", "local"]);
        for (kind, count) in [(kind::ANY, 1), (kind::A, 1), (kind::AAAA, 0)] {
            let answers = records.answers(&query(&name, kind), |_| true);
            assert_eq!(answers.len(), count, "{kind}");
        }
        let unicast = records.answers(&query(&name, kind::A), |question| question.unicast);
        assert_eq!(unicast, Chosen::new());
    }

    #[test]
    fn an_answer_known_for_half_its_life_is_left_out() {
        let records = records();
        for (ttl, count) in [(HOST_TTL / 2, 0), (HOST_TTL / 2 - 1, 1)] {
            let query = Message {
                answers: vec![unique(&records.host_name, ttl, Data::A(ADDRESS))],
                ..query(&records.host_name, kind::A)
            };
            assert_eq!(records.answers(&query, |_| true).len(), count, "{ttl}");
        }
    }

    #[test]
    fn a_record_is_not_repeated_within_a_second() {
        let mut records = records();
        let now = Instant::now();
        let all = records.all();
        let query = query(&records.host_name, kind::ANY);
        let probe = Message::read(&records.probe()).unwrap();
        assert_eq!(records.repeatable(all.clone(), &query, now), all);
        // If `note_multicast` recorded a future jittered timestamp `now + 50ms`,
        // `saturating_duration_since` avoids panicking when another query arrives at `now`.
        records.note_multicast(&[0], now + Duration::from_millis(50));
        let rest = all.get(1..).unwrap();
        let last = now + Duration::from_millis(50);
        for (query, limit) in [(&query, REPEAT_LIMIT), (&probe, PROBE_REPEAT_LIMIT)] {
            let repeatable = |at| records.repeatable(all.clone(), query, at);
            assert_eq!(repeatable(now), rest, "{limit:?}");
            assert_eq!(repeatable(last + limit / 2), rest, "{limit:?}");
            assert_eq!(repeatable(last + limit), all, "{limit:?}");
        }
    }

    #[test]
    fn a_name_with_another_host_s_record_is_taken() {
        let records = records();
        let response = |data| Message {
            answers: vec![unique(&records.host_name, HOST_TTL, data)],
            ..Message::default()
        };
        let theirs = Data::A(Ipv4Addr::new(10, 0, 0, 2));
        let taken = Conflicts {
            host: true,
            instance: false,
        };
        assert_eq!(records.conflicts(&response(theirs)), taken);
        for data in [Data::A(ADDRESS), Data::Aaaa("fd00::1".parse().unwrap())] {
            assert!(!records.conflicts(&response(data)).host);
        }
    }

    #[test]
    fn a_host_that_leaves_a_name_does_not_have_it() {
        let records = records();
        let theirs = Data::A(Ipv4Addr::new(10, 0, 0, 2));
        let goodbye = Message {
            answers: vec![unique(&records.host_name, 0, theirs)],
            ..Message::default()
        };
        assert!(!records.conflicts(&goodbye).host);
    }

    #[test]
    fn a_legacy_resolver_is_answered_as_it_asked() {
        let records = records();
        let query = Message {
            id: 7,
            ..query(&records.host_name, kind::A)
        };
        let answers = records.answers(&query, |_| true);
        let answered = Message::read(&records.legacy_response(&answers, &query)).unwrap();
        assert_eq!((answered.id, &answered.questions), (7, &query.questions));
        assert!(
            answered
                .answers
                .iter()
                .all(|record| record.ttl <= LEGACY_TTL && !record.flush)
        );
    }

    #[test]
    fn goodbye_ends_every_record() {
        let records = records();
        let message = Message::read(&records.goodbye()).unwrap();
        assert_eq!(message.answers.len(), records.all().len());
        assert!(message.answers.iter().all(|record| record.ttl == 0));
    }
}
