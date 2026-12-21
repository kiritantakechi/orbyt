//! Sockets that go direct: every one carries the proxy's bypass mark, which
//! the backends let leave before any rule (config/marks.tsv; proxy-engine
//! D4), so a subscription is fetched whatever the rules say and whether or
//! not a proxy runs.

use std::{io, net::SocketAddr, time::Duration};

use socket2::{Domain, Protocol, Socket, Type};

/// The bypass mark: the backend's own sockets carry it, and wg0's packets.
pub(crate) const BYPASS_MARK: u32 = 0x100;

/// A socket of `kind` for `address`'s family, with the bypass mark.
///
/// # Errors
///
/// When the socket cannot be made or marked, which takes `CAP_NET_ADMIN`.
pub(crate) fn marked(address: &SocketAddr, kind: Type, timeout: Duration) -> io::Result<Socket> {
    let protocol = if kind == Type::STREAM {
        Protocol::TCP
    } else {
        Protocol::UDP
    };
    let socket = Socket::new(Domain::for_address(*address), kind, Some(protocol))?;
    socket.set_mark(BYPASS_MARK)?;
    socket.set_read_timeout(Some(timeout))?;
    socket.set_write_timeout(Some(timeout))?;
    Ok(socket)
}
