//! The addresses of a subscription's host, asked of a resolver directly
//! (proxy-engine D4): the model's bootstrap resolver, else the WAN's, over
//! UDP with the bypass mark, and over TCP when the answer does not fit. The
//! router's own resolver would ask the proxy.

use std::{
    fs,
    io::{self, Read, Write},
    net::{IpAddr, SocketAddr},
    time::Duration,
};

use orbyt_daemon::Random;
use socket2::Type;

use crate::net::{Deadline, Direct};

/// Where netifd writes the resolvers the WAN's DHCP or PPP gave.
pub(crate) const WAN_RESOLVERS: &str = "/tmp/resolv.conf.d/resolv.conf.auto";
/// How long a query sent over UDP waits for its answer before it is sent
/// again, and then before the next resolver is asked.
const QUERY_TIMEOUT: Duration = Duration::from_secs(3);
/// A DNS message over UDP, at most.
const MESSAGE: usize = 4096;
/// The Internet class.
const IN: u16 = 1;

/// Why no address was found.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ResolveError {
    /// No resolver to ask.
    #[error(
        "no resolver: the WAN has none in {WAN_RESOLVERS}, and the model sets no \
         general.bootstrap_resolver"
    )]
    NoResolver,
    /// A resolver says that the name has no address.
    #[error("no address for {0}")]
    NoAddress(String),
    /// No resolver answered; why the last one did not.
    #[error("no answer from {resolver} for {host}")]
    Unanswered {
        host: String,
        resolver: SocketAddr,
        #[source]
        source: io::Error,
    },
}

/// The records asked for. Closed: IP's two families.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Family {
    V4,
    V6,
}

/// A question for a resolver.
#[derive(Debug)]
struct Query {
    /// What its answer starts with.
    id: [u8; 2],
    family: Family,
    message: Vec<u8>,
}

/// The resolvers in a resolv.conf's text, by its `nameserver` lines.
pub(crate) fn resolvers(text: &str) -> Vec<SocketAddr> {
    text.lines()
        .filter_map(|line| line.trim().strip_prefix("nameserver"))
        .filter_map(|address| address.trim().parse::<IpAddr>().ok())
        .map(|address| SocketAddr::new(address, 53))
        .collect()
}

/// The WAN's resolvers, as netifd last wrote them; none when it wrote none.
pub(crate) fn wan_resolvers() -> Vec<SocketAddr> {
    fs::read_to_string(WAN_RESOLVERS)
        .map(|text| resolvers(&text))
        .unwrap_or_default()
}

/// The addresses of `host`, an IP address or a name: the name's IPv4
/// addresses, then its IPv6 ones, from the first of `resolvers` that answers
/// before `deadline`.
///
/// # Errors
///
/// When there is no resolver, none answers, or the name has no address.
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

/// The addresses `resolver` gives for `host`. One that answers for IPv4 and
/// not for IPv6 has answered: some drop the queries they do not know.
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

/// The answer to `query` over UDP: sent twice at most, `wait` apart. What is
/// no answer to it is passed over, and an answer to the first sending is one
/// however late it comes.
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

/// The answer to `query` over TCP, where each message follows its length.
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
    /// The type of the family's records.
    const fn record(self) -> u16 {
        match self {
            Self::V4 => 1,
            Self::V6 => 28,
        }
    }

    /// The address a record of the family holds.
    fn address(self, data: &[u8]) -> Option<IpAddr> {
        match self {
            Self::V4 => <[u8; 4]>::try_from(data).ok().map(IpAddr::from),
            Self::V6 => <[u8; 16]>::try_from(data).ok().map(IpAddr::from),
        }
    }
}

impl Query {
    /// The query for `host`'s addresses of `family`, recursion desired.
    ///
    /// # Errors
    ///
    /// When `host` is no host name.
    fn new(host: &str, family: Family) -> io::Result<Self> {
        let id = Random::bytes()?;
        let mut message = Vec::with_capacity(host.len() + 18);
        message.extend(id);
        // Recursion desired; one question.
        message.extend([0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]);
        for label in host.trim_end_matches('.').split('.') {
            let length = u8::try_from(label.len())
                .ok()
                .filter(|&length| (1..64).contains(&length))
                .ok_or_else(|| {
                    io::Error::new(
                        io::ErrorKind::InvalidInput,
                        format!("{host} is no host name"),
                    )
                })?;
            message.push(length);
            message.extend(label.as_bytes());
        }
        message.push(0);
        message.extend(family.record().to_be_bytes());
        message.extend(IN.to_be_bytes());
        Ok(Self {
            id,
            family,
            message,
        })
    }

    /// Whether `message` is an answer, and to this query.
    fn is_answered_by(&self, message: &[u8]) -> bool {
        message.starts_with(&self.id) && message.get(2).is_some_and(|flags| flags & 0x80 != 0)
    }

    /// The addresses `answer` gives; empty when the name has none.
    ///
    /// # Errors
    ///
    /// When the resolver says that it failed, or the answer is malformed.
    fn addresses(&self, answer: &[u8]) -> io::Result<Vec<IpAddr>> {
        match answer.get(3).map(|flags| flags & 0x0f) {
            Some(0) => records(answer, self.family)
                .ok_or_else(|| io::Error::other("the answer is malformed")),
            // NXDOMAIN: no address.
            Some(3) => Ok(Vec::new()),
            Some(code) => Err(io::Error::other(format!("the lookup failed: code {code}"))),
            None => Err(io::Error::other("the answer is malformed")),
        }
    }
}

/// Whether `answer` was cut to fit its datagram.
fn is_truncated(answer: &[u8]) -> bool {
    answer.get(2).is_some_and(|flags| flags & 0x02 != 0)
}

/// The addresses of `family` in `answer`'s records; `None` when it is
/// malformed.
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
        at = skip_name(answer, at)? + 4;
    }
    let mut addresses = Vec::new();
    for _ in 0..records {
        at = skip_name(answer, at)?;
        let (record, class, length) = (field(at)?, field(at + 2)?, usize::from(field(at + 8)?));
        let data = answer.get(at + 10..at + 10 + length)?;
        if record == family.record() && class == IN {
            addresses.extend(family.address(data));
        }
        at += 10 + length;
    }
    Some(addresses)
}

/// Where the name at `at` ends: after its labels and their zero, or after
/// the pointer that ends it.
fn skip_name(message: &[u8], mut at: usize) -> Option<usize> {
    loop {
        let length = *message.get(at)?;
        match length {
            0 => return Some(at + 1),
            _ if length & 0xc0 == 0xc0 => return Some(at + 2),
            _ => at += 1 + usize::from(length),
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{net::UdpSocket, thread};

    use super::*;
    use crate::testing::Peer;

    /// A deadline no test reaches.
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
        let text = "search lan\nnameserver 203.0.113.53\nnameserver 2001:db8::53\nnameserver bad\n";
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
    fn query_asks_one_question() {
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
    }

    /// The answer `code` to `query`, a query for sub.example.net: a CNAME,
    /// then the addresses.
    fn answer(query: &[u8], code: u8, addresses: &[[u8; 4]]) -> Vec<u8> {
        let count = u8::try_from(addresses.len() + 1).unwrap();
        let mut message: Vec<u8> = query
            .iter()
            .copied()
            .take(2)
            .chain([0x81, 0x80 | code, 0, 1, 0, count, 0, 0, 0, 0])
            .chain(query.iter().copied().skip(12))
            .collect();
        // sub.example.net CNAME cdn.example.net, the name by a pointer.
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

    /// A socket connected to `resolver`, without the mark, which takes a
    /// capability.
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
                // Another query's answer, before the one waited for.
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
