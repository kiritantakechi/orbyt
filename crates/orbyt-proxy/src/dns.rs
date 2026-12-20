//! The addresses of a subscription's host, asked of a resolver directly
//! (proxy-engine D4): the model's bootstrap resolver, else the WAN's, over
//! UDP with the bypass mark. The router's own resolver would ask the proxy.

use std::{
    fs, io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr, UdpSocket},
    time::Duration,
};

use orbyt_daemon::Random;
use socket2::Type;

use crate::net;

/// Where netifd writes the resolvers the WAN's DHCP or PPP gave.
pub(crate) const WAN_RESOLVERS: &str = "/tmp/resolv.conf.d/resolv.conf.auto";
/// How long one query waits for its answer.
const QUERY_TIMEOUT: Duration = Duration::from_secs(3);
/// Queries to each resolver before the next is asked.
const ATTEMPTS: usize = 2;
/// A DNS message over UDP, at most.
const MESSAGE: usize = 4096;
/// The record types asked for.
const A: u16 = 1;
const AAAA: u16 = 28;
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
    /// The resolvers have no address for the name, or did not answer.
    #[error("no address for {0}")]
    NoAddress(String),
    /// A socket failed.
    #[error("cannot ask a resolver")]
    Io(#[from] io::Error),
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
/// addresses, or its IPv6 ones when it has none, from the first of
/// `resolvers` that answers.
///
/// # Errors
///
/// When there is no resolver, or none has an address for the name.
pub(crate) fn resolve(host: &str, resolvers: &[SocketAddr]) -> Result<Vec<IpAddr>, ResolveError> {
    if let Ok(address) = host.parse::<IpAddr>() {
        return Ok(vec![address]);
    }
    if resolvers.is_empty() {
        return Err(ResolveError::NoResolver);
    }
    for kind in [A, AAAA] {
        for resolver in resolvers {
            match ask(host, kind, resolver) {
                Ok(addresses) if !addresses.is_empty() => return Ok(addresses),
                Ok(_) => break,
                Err(error) => log::debug!("{resolver}: no answer for {host}: {error}"),
            }
        }
    }
    Err(ResolveError::NoAddress(host.to_owned()))
}

/// The addresses of `kind` for `host` that `resolver` gives.
fn ask(host: &str, kind: u16, resolver: &SocketAddr) -> io::Result<Vec<IpAddr>> {
    let socket: UdpSocket = net::marked(resolver, Type::DGRAM, QUERY_TIMEOUT)?.into();
    socket.connect(resolver)?;
    let mut last = io::Error::from(io::ErrorKind::TimedOut);
    for _ in 0..ATTEMPTS {
        let id = u16::from_be_bytes(Random::bytes()?);
        socket.send(&query(id, host, kind)?)?;
        let mut buffer = [0; MESSAGE];
        match socket.recv(&mut buffer) {
            Ok(length) => match buffer
                .get(..length)
                .and_then(|message| answers(message, id, kind))
            {
                Some(addresses) => return Ok(addresses),
                None => last = io::Error::other("a malformed answer"),
            },
            Err(error) => last = error,
        }
    }
    Err(last)
}

/// A query for `kind` records of `host`, recursion desired.
fn query(id: u16, host: &str, kind: u16) -> io::Result<Vec<u8>> {
    let mut message = Vec::with_capacity(host.len() + 18);
    message.extend(id.to_be_bytes());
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
    message.extend(kind.to_be_bytes());
    message.extend(IN.to_be_bytes());
    Ok(message)
}

/// The addresses of `kind` an answer to the query `id` holds; empty when the
/// name has none, `None` when the message is no such answer.
fn answers(message: &[u8], id: u16, kind: u16) -> Option<Vec<IpAddr>> {
    let field = |at: usize| {
        message
            .get(at..at + 2)
            .and_then(|bytes| bytes.try_into().ok())
            .map(u16::from_be_bytes)
    };
    let flags = field(2)?;
    let is_answer = field(0)? == id && flags & 0x8000 != 0;
    match flags & 0x000f {
        _ if !is_answer => return None,
        0 => {}
        // NXDOMAIN: no address.
        3 => return Some(Vec::new()),
        _ => return None,
    }
    let questions = field(4)?;
    let records = field(6)?;
    let mut at = 12;
    for _ in 0..questions {
        at = skip_name(message, at)? + 4;
    }
    let mut addresses = Vec::new();
    for _ in 0..records {
        at = skip_name(message, at)?;
        let (record, class, length) = (field(at)?, field(at + 2)?, usize::from(field(at + 8)?));
        let data = message.get(at + 10..at + 10 + length)?;
        if record == kind && class == IN {
            let address = match kind {
                A => <[u8; 4]>::try_from(data)
                    .ok()
                    .map(|bytes| IpAddr::V4(Ipv4Addr::from(bytes))),
                _ => <[u8; 16]>::try_from(data)
                    .ok()
                    .map(|bytes| IpAddr::V6(Ipv6Addr::from(bytes))),
            };
            addresses.extend(address);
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
    use super::*;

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
            resolve("203.0.113.50", &[]).unwrap(),
            ["203.0.113.50".parse::<IpAddr>().unwrap()]
        );
        assert!(matches!(
            resolve("example.net", &[]),
            Err(ResolveError::NoResolver)
        ));
    }

    #[test]
    fn query_asks_one_question() {
        let message = query(0x1234, "releases.example.net", A).unwrap();
        assert_eq!(message.get(..4), Some([0x12, 0x34, 0x01, 0x00].as_slice()));
        assert_eq!(message.get(12..21), Some(b"\x08releases".as_slice()));
        assert_eq!(
            message.get(message.len() - 4..),
            Some([0, 1, 0, 1].as_slice())
        );
        assert!(query(1, "a..b", A).is_err());
    }

    /// An answer to `query`'s question: a CNAME, then the addresses.
    fn answer(id: u16, rcode: u8, addresses: &[[u8; 4]]) -> Vec<u8> {
        let count = u8::try_from(addresses.len() + 1).unwrap();
        let mut message: Vec<u8> = id
            .to_be_bytes()
            .into_iter()
            .chain([0x81, 0x80 | rcode, 0, 1, 0, count, 0, 0, 0, 0])
            .chain(
                query(id, "sub.example.net", A)
                    .unwrap()
                    .into_iter()
                    .skip(12),
            )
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
        let message = answer(7, 0, &[[203, 0, 113, 50], [203, 0, 113, 51]]);
        assert_eq!(
            answers(&message, 7, A).unwrap(),
            [
                "203.0.113.50".parse::<IpAddr>().unwrap(),
                "203.0.113.51".parse().unwrap(),
            ]
        );
    }

    #[test]
    fn other_messages_are_no_answer() {
        let message = answer(7, 0, &[[203, 0, 113, 50]]);
        assert!(answers(&message, 8, A).is_none());
        assert_eq!(answers(&answer(7, 3, &[]), 7, A), Some(Vec::new()));
        assert!(answers(&answer(7, 2, &[]), 7, A).is_none());
        assert!(answers(message.get(..20).unwrap(), 7, A).is_none());
    }
}
