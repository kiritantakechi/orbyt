//! The names the responder takes, the records under them, and the messages
//! made of the records.

use std::{
    net::IpAddr,
    time::{Duration, Instant},
};

use super::dns::{self, Data, Label, Message, Name, Question, Record, kind};
use crate::host::Host;

/// The port the share listens on.
const SMB_PORT: u16 = 445;
/// How long records of the host's name are kept (RFC 6762 §10): A, AAAA
/// and SRV.
const HOST_TTL: u32 = 120;
/// How long the other records are kept.
const OTHER_TTL: u32 = 4500;
/// The most a legacy unicast answer may give (RFC 6762 §6.7).
const LEGACY_TTL: u32 = 10;
/// How soon a record is multicast again at the most (RFC 6762 §6).
const REPEAT_LIMIT: Duration = Duration::from_secs(1);

/// How many times each name was found taken, and another tried.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub(super) struct Renames {
    pub(super) host: u32,
    pub(super) instance: u32,
}

/// Which of the names another host on the LAN has.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Conflicts {
    pub(super) host: bool,
    pub(super) instance: bool,
}

impl Conflicts {
    /// Whether another host has either name.
    pub(super) fn any(self) -> bool {
        self.host || self.instance
    }
}

/// The router's records, by the names a run of the responder takes.
#[derive(Debug)]
pub(super) struct Records {
    /// The router's name, `<name>.local`.
    pub(super) host_name: Name,
    /// The share's, `<Name>._smb._tcp.local`.
    pub(super) instance_name: Name,
    owned: Vec<Owned>,
}

/// One of the router's records.
#[derive(Debug, Clone)]
struct Owned {
    record: Record,
    /// When it was last multicast.
    multicast: Option<Instant>,
}

/// Records chosen among the router's, by their place there.
type Chosen = Vec<usize>;

impl Records {
    /// The records of `host`, under the names it gives after `renames`.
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
            target: host_name.clone(),
            port: SMB_PORT,
        };
        // Nothing to say about the share: one empty string, the least a TXT
        // record holds (RFC 6763 §6.1).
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

    /// Every record.
    pub(super) fn all(&self) -> Chosen {
        (0..self.owned.len()).collect()
    }

    /// The records that answer `query`'s questions, those that ask for a
    /// unicast answer or the others, but for what the asker knows.
    pub(super) fn answers(
        &self,
        query: &Message,
        is_unicast: impl Fn(&Question) -> bool,
    ) -> Chosen {
        self.choose(|_, record| {
            !is_known(query, record)
                && query
                    .questions
                    .iter()
                    .any(|question| is_unicast(question) && is_answer(question, record))
        })
    }

    /// The records of `chosen` that were not multicast a moment ago.
    pub(super) fn repeatable(&self, chosen: Chosen, now: Instant) -> Chosen {
        chosen
            .into_iter()
            .filter(|&index| {
                self.owned
                    .get(index)
                    .and_then(|owned| owned.multicast)
                    .is_none_or(|last| now.duration_since(last) >= REPEAT_LIMIT)
            })
            .collect()
    }

    /// Whether one of `chosen` may be another host's too.
    pub(super) fn is_any_shared(&self, chosen: &[usize]) -> bool {
        self.at(chosen).any(|record| !record.flush)
    }

    /// Notes that `chosen` are multicast `at` that time.
    pub(super) fn note_multicast(&mut self, chosen: &[usize], at: Instant) {
        for &index in chosen {
            if let Some(owned) = self.owned.get_mut(index) {
                owned.multicast = Some(at);
            }
        }
    }

    /// Which names another host has: whether its `response` holds a record
    /// of the name, of a type the router has there, that the router does not
    /// have (RFC 6762 §8.1 and §9). A record that ends says that its host
    /// leaves the name.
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

    /// A probe of the unique names, their proposed records in the authority
    /// section (RFC 6762 §8.1).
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

    /// A response of `chosen` and the records that go with them.
    pub(super) fn response(&self, chosen: &[usize]) -> Vec<u8> {
        self.reply(chosen, Message::default(), Record::clone)
    }

    /// The response of `chosen` to a legacy resolver's `query`: with its id
    /// and its questions, and short lifetimes.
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

    /// Every record with a lifetime of 0, so that caches drop them.
    pub(super) fn goodbye(&self) -> Vec<u8> {
        self.reply(&self.all(), Message::default(), |record| Record {
            ttl: 0,
            ..record.clone()
        })
    }

    /// `message` as the response of `chosen` and what goes with them, each
    /// record as `written` makes it.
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

    /// The records that go with `answers` (RFC 6763 §12): a service's SRV,
    /// TXT and addresses with its PTR, the addresses with an SRV.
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

    /// The records of `chosen`.
    fn at(&self, chosen: &[usize]) -> impl Iterator<Item = &Record> {
        chosen
            .iter()
            .filter_map(|&index| self.owned.get(index))
            .map(|owned| &owned.record)
    }

    /// The records `is_wanted` is true of, by their place and themselves.
    fn choose(&self, is_wanted: impl Fn(usize, &Record) -> bool) -> Chosen {
        self.records()
            .enumerate()
            .filter(|(index, record)| is_wanted(*index, record))
            .map(|(index, _)| index)
            .collect()
    }
}

/// A record the router alone has.
fn unique(name: &Name, ttl: u32, data: Data) -> Record {
    Record {
        name: name.clone(),
        flush: true,
        ttl,
        data,
    }
}

/// A record other hosts may have too.
fn shared(name: &Name, data: Data) -> Record {
    Record {
        name: name.clone(),
        flush: false,
        ttl: OTHER_TTL,
        data,
    }
}

/// Whether `record` answers `question`.
fn is_answer(question: &Question, record: &Record) -> bool {
    question.name == record.name
        && (question.kind == kind::ANY || question.kind == record.data.kind())
}

/// Whether the asker of `query` knows `record` for at least half its life
/// (RFC 6762 §7.1).
fn is_known(query: &Message, record: &Record) -> bool {
    query.answers.iter().any(|known| {
        known.name == record.name && known.data == record.data && known.ttl >= record.ttl / 2
    })
}

/// The host's label after `renames` renames: `name`, `name-2`, `name-3`…
fn host_label(name: &str, renames: u32) -> Label {
    match renames {
        0 => Label::new(name, ""),
        _ => Label::new(name, &format!("-{}", renames + 1)),
    }
}

/// The service's label after `renames` renames: `Name`, `Name (2)`…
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

    /// The records of a router `Orbyt` at [`ADDRESS`].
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

    /// The types of the answers and the additional records of a message.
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
        assert_eq!(records.repeatable(all.clone(), now), all);
        records.note_multicast(&[0], now);
        let rest = all.get(1..).unwrap();
        assert_eq!(records.repeatable(all.clone(), now), rest);
        assert_eq!(records.repeatable(all.clone(), now + REPEAT_LIMIT), all);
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
        // Its own record, and a type it has none of, conflict with nothing.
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
