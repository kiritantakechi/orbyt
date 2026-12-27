//! Direct DNS resolution for subscription hosts.
//!
//! Queries the model's `general.bootstrap_resolver` (or WAN resolvers written
//! by `netifd`) directly using sockets carrying the proxy bypass mark, falling
//! back from UDP to TCP on truncated (`TC`) responses so subscription lookups
//! never depend on or loop through a running proxy.

use std::{
    fs,
    io::{self, Read, Write},
    net::{IpAddr, SocketAddr},
    time::Duration,
};

use orbyt_daemon::Random;
use socket2::Type;

use crate::net::{Deadline, Direct};

/// File where `netifd` records upstream DNS servers learned via WAN DHCP/PPP.
pub(crate) const WAN_RESOLVERS: &str = "/tmp/resolv.conf.d/resolv.conf.auto";
/// Per-attempt UDP DNS query timeout before retrying once and advancing to the
/// next resolver.
const QUERY_TIMEOUT: Duration = Duration::from_secs(3);
/// Maximum UDP DNS response buffer size.
const MESSAGE: usize = 4096;
/// Maximum uncompressed wire length of a DNS domain name (RFC 1035 §2.3.4).
const MAX_WIRE_NAME: usize = 255;
/// DNS Internet class (`IN`).
const IN: u16 = 1;

/// Failure resolving a subscription host's IP addresses.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ResolveError {
    /// Neither `general.bootstrap_resolver` nor WAN resolvers were available.
    #[error(
        "no resolver: the WAN has none in {WAN_RESOLVERS}, and the model sets no \
         general.bootstrap_resolver"
    )]
    NoResolver,
    /// Authoritative/recursive answer returned no `A` or `AAAA` records.
    #[error("no address for {0}")]
    NoAddress(String),
    /// All configured resolvers failed to answer before the deadline.
    #[error("no answer from {resolver} for {host}")]
    Unanswered {
        host: String,
        resolver: SocketAddr,
        #[source]
        source: io::Error,
    },
}

/// Queried IP address family. Closed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Family {
    V4,
    V6,
}

/// Serialized DNS query packet and expected response correlation metadata.
#[derive(Debug)]
struct Query {
    id: [u8; 2],
    family: Family,
    message: Vec<u8>,
}

/// Extracts `nameserver <ip>` entries on port 53 from `resolv.conf` text.
pub(crate) fn resolvers(text: &str) -> Vec<SocketAddr> {
    text.lines()
        .filter_map(|line| {
            let line = line.split('#').next()?;
            let mut fields = line.split_whitespace();
            (fields.next() == Some("nameserver")).then_some(fields.next()?)
        })
        .filter_map(|address| address.parse::<IpAddr>().ok())
        .map(|address| SocketAddr::new(address, 53))
        .collect()
}

/// Reads the router's current WAN DNS resolvers from [`WAN_RESOLVERS`], or an
/// empty list if the file is absent or unreadable.
pub(crate) fn wan_resolvers() -> Vec<SocketAddr> {
    fs::read_to_string(WAN_RESOLVERS).map_or_default(|text| resolvers(&text))
}

/// Resolves `host` (either an IP literal or a domain name) to its IPv4
/// addresses followed by its IPv6 addresses using the first responsive
/// server in `resolvers` before `deadline`.
///
/// # Errors
///
/// Returns [`ResolveError`] if `resolvers` is empty, every resolver times out
/// or errors, or `host` has no `A`/`AAAA` records.
pub(crate) fn resolve(
    host: &str,
    resolvers: &[SocketAddr],
    deadline: Deadline,
) -> Result<Vec<IpAddr>, ResolveError> {
    if let Ok(address) = host.parse::<IpAddr>() {
        return Ok(vec![address]);
    }
    let mut failure = ResolveError::NoResolver;
    for &resolver in resolvers {
        match ask(host, resolver, deadline) {
            Ok(addresses) if addresses.is_empty() => {
                return Err(ResolveError::NoAddress(host.to_owned()));
            }
            Ok(addresses) => return Ok(addresses),
            Err(source) => {
                log::debug!("{resolver}: no answer for {host}: {source}");
                failure = ResolveError::Unanswered {
                    host: host.to_owned(),
                    resolver,
                    source,
                };
            }
        }
    }
    Err(failure)
}

/// Queries `resolver` for `host`'s `A` and `AAAA` records; tolerates `AAAA`
/// query drops once `A` succeeds because some upstream servers drop IPv6 queries.
fn ask(host: &str, resolver: SocketAddr, deadline: Deadline) -> io::Result<Vec<IpAddr>> {
    let mut socket = Direct::connect(resolver, Type::DGRAM, deadline)?;
    let mut lookup = |family| {
        let query = Query::new(host, family)?;
        let answer = exchange(&mut socket, &query, deadline, QUERY_TIMEOUT)?;
        let answer = if is_truncated(&answer) {
            let mut stream = Direct::connect(resolver, Type::STREAM, deadline)?;
            exchange_framed(&mut stream, &query)?
        } else {
            answer
        };
        query.addresses(&answer)
    };
    let mut addresses = lookup(Family::V4)?;
    match lookup(Family::V6) {
        Ok(more) => addresses.extend(more),
        Err(error) => log::debug!("{resolver}: no answer for {host}'s IPv6 addresses: {error}"),
    }
    Ok(addresses)
}

/// Exchanges `query` over UDP with up to one retransmission after `wait`,
/// ignoring stray packets and accepting a delayed reply to the initial attempt.
fn exchange(
    socket: &mut Direct,
    query: &Query,
    deadline: Deadline,
    wait: Duration,
) -> io::Result<Vec<u8>> {
    let mut send = || {
        socket.set_deadline(deadline.within(wait));
        socket.write_all(&query.message)?;
        loop {
            let mut buffer = [0; MESSAGE];
            let length = socket.read(&mut buffer)?;
            let message = buffer.get(..length).unwrap_or_default();
            if query.is_answered_by(message) {
                return Ok(message.to_vec());
            }
        }
    };
    send().or_else(|_: io::Error| send())
}

/// Exchanges `query` over TCP using 2-byte big-endian length framing (RFC 1035 §4.2.2).
fn exchange_framed(stream: &mut (impl Read + Write), query: &Query) -> io::Result<Vec<u8>> {
    let length = u16::try_from(query.message.len()).map_err(io::Error::other)?;
    stream.write_all(&[length.to_be_bytes().as_slice(), &query.message].concat())?;
    let mut length = [0; 2];
    stream.read_exact(&mut length)?;
    let mut message = vec![0; usize::from(u16::from_be_bytes(length))];
    stream.read_exact(&mut message)?;
    if query.is_answered_by(&message) {
        Ok(message)
    } else {
        Err(io::Error::other("an answer to another query"))
    }
}

impl Family {
    const fn record(self) -> u16 {
        match self {
            Self::V4 => 1,
            Self::V6 => 28,
        }
    }

    fn address(self, data: &[u8]) -> Option<IpAddr> {
        match self {
            Self::V4 => <[u8; 4]>::try_from(data).ok().map(IpAddr::from),
            Self::V6 => <[u8; 16]>::try_from(data).ok().map(IpAddr::from),
        }
    }
}

impl Query {
    /// Builds a recursive (`RD`) DNS query packet for `host` in `family`.
    ///
    /// # Errors
    ///
    /// Returns [`io::ErrorKind::InvalidInput`] if `host` has empty or `>63`-byte
    /// labels or exceeds 255 octets in DNS wire representation.
    fn new(host: &str, family: Family) -> io::Result<Self> {
        let invalid = || {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                format!("{host} is no host name"),
            )
        };
        let id = Random::bytes()?;
        let mut message = Vec::with_capacity(host.len() + 18);
        message.extend(id);
        // Header: standard query with RD=1 and QDCOUNT=1.
        message.extend([0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]);
        for label in host.trim_end_matches('.').split('.') {
            let length = u8::try_from(label.len())
                .ok()
                .filter(|&length| (1..64).contains(&length))
                .ok_or_else(invalid)?;
            message.push(length);
            message.extend(label.as_bytes());
        }
        message.push(0);
        if message.len() - 12 > MAX_WIRE_NAME {
            return Err(invalid());
        }
        message.extend(family.record().to_be_bytes());
        message.extend(IN.to_be_bytes());
        Ok(Self {
            id,
            family,
            message,
        })
    }

    /// Returns `true` when `message` carries `QR=1` and matches `self.id`.
    fn is_answered_by(&self, message: &[u8]) -> bool {
        message.starts_with(&self.id) && message.get(2).is_some_and(|flags| flags & 0x80 != 0)
    }

    /// Extracts matching `A` or `AAAA` addresses from `answer`, returning an
    /// empty vector on `NXDOMAIN` (`RCODE=3`).
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if `RCODE` indicates server failure or `answer`
    /// is malformed.
    fn addresses(&self, answer: &[u8]) -> io::Result<Vec<IpAddr>> {
        match answer.get(3).map(|flags| flags & 0x0f) {
            Some(0) => records(answer, self.family)
                .ok_or_else(|| io::Error::other("the answer is malformed")),
            // NXDOMAIN: domain does not exist.
            Some(3) => Ok(Vec::new()),
            Some(code) => Err(io::Error::other(format!("the lookup failed: code {code}"))),
            None => Err(io::Error::other("the answer is malformed")),
        }
    }
}

/// Returns `true` when the DNS header `TC` (truncated) flag is set.
fn is_truncated(answer: &[u8]) -> bool {
    answer.get(2).is_some_and(|flags| flags & 0x02 != 0)
}

/// Parses the answer section of `answer` and collects records matching `family`.
fn records(answer: &[u8], family: Family) -> Option<Vec<IpAddr>> {
    let field = |at: usize| {
        answer
            .get(at..at + 2)
            .and_then(|bytes| bytes.try_into().ok())
            .map(u16::from_be_bytes)
    };
    let questions = field(4)?;
    let records = field(6)?;
    let mut at = 12;
    for _ in 0..questions {
        at = skip_name(answer, at)?.checked_add(4)?;
        answer.get(..at)?;
    }
    let mut addresses = Vec::new();
    for _ in 0..records {
        at = skip_name(answer, at)?;
        let (record, class, length) = (field(at)?, field(at + 2)?, usize::from(field(at + 8)?));
        let end = at.checked_add(10)?.checked_add(length)?;
        let data = answer.get(at + 10..end)?;
        if record == family.record() && class == IN {
            addresses.extend(family.address(data));
        }
        at = end;
    }
    Some(addresses)
}

/// Advances past the wire-encoded domain name starting at `at`, validating
/// label lengths (`1..=63`), total uncompressed length (`<= 255`), and
/// 2-byte compression pointers (`0xc0..=0xff`).
fn skip_name(message: &[u8], mut at: usize) -> Option<usize> {
    let mut total = 1_usize;
    loop {
        let length = *message.get(at)?;
        match length {
            0 => return Some(at + 1),
            1..=63 => {
                let step = 1 + usize::from(length);
                total += step;
                if total > MAX_WIRE_NAME {
                    return None;
                }
                at += step;
                message.get(..at)?;
            }
            0xc0..=0xff => {
                message.get(at + 1)?;
                return Some(at + 2);
            }
            64..=0xbf => return None,
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{net::UdpSocket, thread};

    use super::*;
    use crate::testing::Peer;

    fn later() -> Deadline {
        Deadline::after(Duration::from_secs(60))
    }

    fn addresses(addresses: &[&str]) -> Vec<IpAddr> {
        addresses
            .iter()
            .map(|address| address.parse().unwrap())
            .collect()
    }

    #[test]
    fn resolv_conf_names_the_resolvers() {
        let text = "search lan\nnameserver 203.0.113.53 # wan\nnameservers 1.1.1.1\nnameserver 2001:db8::53\nnameserver bad\n";
        assert_eq!(
            resolvers(text),
            [
                "203.0.113.53:53".parse::<SocketAddr>().unwrap(),
                "[2001:db8::53]:53".parse().unwrap(),
            ]
        );
    }

    #[test]
    fn address_needs_no_resolver() {
        assert_eq!(
            resolve("203.0.113.50", &[], later()).unwrap(),
            addresses(&["203.0.113.50"])
        );
        assert!(matches!(
            resolve("example.net", &[], later()),
            Err(ResolveError::NoResolver)
        ));
    }

    #[test]
    fn query_asks_one_question_and_rejects_overlong_names() {
        let query = Query::new("releases.example.net", Family::V6).unwrap();
        let message = query.message;
        assert_eq!(message.get(..2), Some(query.id.as_slice()));
        assert_eq!(message.get(2..4), Some([0x01, 0x00].as_slice()));
        assert_eq!(message.get(12..21), Some(b"\x08releases".as_slice()));
        assert_eq!(
            message.get(message.len() - 4..),
            Some([0, 28, 0, 1].as_slice())
        );
        assert!(Query::new("a..b", Family::V4).is_err());
        let overlong = [
            "a".repeat(63),
            "b".repeat(63),
            "c".repeat(63),
            "d".repeat(63),
            "ee".to_owned(),
        ]
        .join(".");
        assert!(Query::new(&overlong, Family::V4).is_err());
    }

    #[test]
    fn skip_name_rejects_truncated_pointers_and_reserved_label_bits() {
        assert_eq!(skip_name(&[0xc0], 0), None);
        assert_eq!(skip_name(&[0x40, b'a', 0], 0), None);
        assert_eq!(skip_name(&[0xc0, 0x0c], 0), Some(2));
    }

    fn answer(query: &[u8], code: u8, addresses: &[[u8; 4]]) -> Vec<u8> {
        let count = u8::try_from(addresses.len() + 1).unwrap();
        let mut message: Vec<u8> = query
            .iter()
            .copied()
            .take(2)
            .chain([0x81, 0x80 | code, 0, 1, 0, count, 0, 0, 0, 0])
            .chain(query.iter().copied().skip(12))
            .collect();
        message.extend([
            0xc0, 12, 0, 5, 0, 1, 0, 0, 0, 60, 0, 6, 3, b'c', b'd', b'n', 0xc0, 16,
        ]);
        for address in addresses {
            message.extend([0xc0, 12, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4]);
            message.extend(address);
        }
        message
    }

    #[test]
    fn answer_gives_its_addresses() {
        let query = Query::new("sub.example.net", Family::V4).unwrap();
        let two = answer(&query.message, 0, &[[203, 0, 113, 50], [203, 0, 113, 51]]);
        assert_eq!(
            query.addresses(&two).unwrap(),
            addresses(&["203.0.113.50", "203.0.113.51"])
        );
        let none = answer(&query.message, 3, &[]);
        assert_eq!(query.addresses(&none).unwrap(), addresses(&[]));
        let failed = answer(&query.message, 2, &[]);
        assert!(query.addresses(&failed).is_err());
        assert!(query.addresses(two.get(..20).unwrap()).is_err());
    }

    fn socket(resolver: &UdpSocket) -> Direct {
        let socket = UdpSocket::bind("127.0.0.1:0").unwrap();
        socket.connect(resolver.local_addr().unwrap()).unwrap();
        Direct::unmarked(socket.into(), later())
    }

    #[test]
    fn late_answer_to_the_first_sending_is_taken() {
        let resolver = UdpSocket::bind("127.0.0.1:0").unwrap();
        let mut socket = socket(&resolver);
        let query = Query::new("sub.example.net", Family::V4).unwrap();
        let taken = thread::scope(|scope| {
            scope.spawn(|| {
                let mut first = [0; MESSAGE];
                let (length, client) = resolver.recv_from(&mut first).unwrap();
                resolver.recv_from(&mut [0; MESSAGE]).unwrap();
                let answer = answer(first.get(..length).unwrap(), 0, &[[203, 0, 113, 50]]);
                let stray: Vec<u8> = answer.iter().map(|byte| !byte).collect();
                resolver.send_to(&stray, client).unwrap();
                resolver.send_to(&answer, client).unwrap();
            });
            exchange(&mut socket, &query, later(), Duration::from_millis(100)).unwrap()
        });
        assert_eq!(
            query.addresses(&taken).unwrap(),
            addresses(&["203.0.113.50"])
        );
    }

    #[test]
    fn truncated_answer_is_told_from_a_whole_one() {
        let query = Query::new("sub.example.net", Family::V4).unwrap();
        let mut cut = answer(&query.message, 0, &[]);
        assert!(!is_truncated(&cut));
        *cut.get_mut(2).unwrap() |= 0x02;
        assert!(is_truncated(&cut));
    }

    #[test]
    fn message_over_tcp_follows_its_length() {
        let query = Query::new("sub.example.net", Family::V4).unwrap();
        let answer = answer(&query.message, 0, &[[203, 0, 113, 50]]);
        let framed = |message: &[u8]| {
            let length = u16::try_from(message.len()).unwrap().to_be_bytes();
            [length.as_slice(), message].concat()
        };
        let mut stream = Peer::new(framed(&answer));
        assert_eq!(exchange_framed(&mut stream, &query).unwrap(), answer);
        assert_eq!(stream.heard, framed(&query.message));
        let mut stream = Peer::new(framed(&query.message));
        assert!(exchange_framed(&mut stream, &query).is_err());
    }
}
