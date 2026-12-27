//! Interface-scoped UDP multicast, UDP unicast, and TCP listener sockets.
//!
//! Datagram sockets bind to their specific multicast group or interface address
//! rather than `0.0.0.0` / `::` so other local services without `SO_REUSEPORT`
//! (such as a DNS listener bound to `127.0.0.1:5353`) can coexist on the same
//! port regardless of startup order.

use std::{
    io,
    net::{IpAddr, SocketAddr, SocketAddrV6},
};

use compio::net::{TcpListener, UdpSocket};
use socket2::{Domain, InterfaceIndexOrAddress, Protocol, Socket, Type};

/// Network interface identified by kernel name and index.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Interface {
    /// Interface name passed to `SO_BINDTODEVICE`.
    pub(crate) name: String,
    /// Kernel interface index used for multicast group membership and IPv6 scope IDs.
    pub(crate) index: u32,
}

impl Interface {
    /// Resolves the kernel interface index for `name`.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if no interface named `name` exists.
    pub(crate) fn find(name: &str) -> io::Result<Self> {
        let probe = Socket::new(Domain::IPV4, Type::DGRAM.cloexec(), None)?;
        let index = rustix::net::netdevice::name_to_index(&probe, name)?;
        Ok(Self {
            name: name.to_owned(),
            index,
        })
    }
}

/// Opens a non-blocking UDP socket bound and joined to `group` on `interface`
/// with outgoing multicast hop limit `ttl` and multicast loopback disabled.
///
/// # Errors
///
/// Returns an [`io::Error`] if socket creation, binding, or multicast
/// membership fails (for example when `interface` has no address in `group`'s
/// family).
pub(crate) fn multicast_socket(
    interface: &Interface,
    group: SocketAddr,
    ttl: u32,
) -> io::Result<UdpSocket> {
    let socket = datagram_socket(interface, group)?;
    match group.ip() {
        IpAddr::V4(address) => {
            socket.set_multicast_all_v4(false)?;
            socket.bind(&group.into())?;
            socket
                .join_multicast_v4_n(&address, &InterfaceIndexOrAddress::Index(interface.index))?;
            socket.set_multicast_loop_v4(false)?;
            socket.set_multicast_ttl_v4(ttl)?;
            socket.set_ttl_v4(ttl)?;
        }
        IpAddr::V6(address) => {
            socket.set_multicast_all_v6(false)?;
            socket.bind(&scoped(group, interface).into())?;
            socket.join_multicast_v6(&address, interface.index)?;
            socket.set_multicast_if_v6(interface.index)?;
            socket.set_multicast_loop_v6(false)?;
            socket.set_multicast_hops_v6(ttl)?;
            socket.set_unicast_hops_v6(ttl)?;
        }
    }
    socket.set_nonblocking(true)?;
    UdpSocket::from_std(socket.into())
}

/// Opens a non-blocking UDP socket bound to `interface`'s primary source
/// address for `group` on `group.port()`, receiving unicast probe replies and
/// unicast queries.
///
/// # Errors
///
/// Returns an [`io::Error`] if `interface` has no route/source address for
/// `group`'s family or binding fails.
pub(crate) fn unicast_socket(interface: &Interface, group: SocketAddr) -> io::Result<UdpSocket> {
    // Connecting a UDP socket performs a kernel route lookup without sending
    // packets, yielding the outgoing source address on `interface`.
    let probe = datagram_socket(interface, group)?;
    probe.connect(&scoped(group, interface).into())?;
    let mut source = probe
        .local_addr()?
        .as_socket()
        .ok_or_else(|| io::Error::other("datagram socket returned no IP socket address"))?;
    source.set_port(group.port());
    let socket = datagram_socket(interface, group)?;
    socket.bind(&source.into())?;
    socket.set_nonblocking(true)?;
    UdpSocket::from_std(socket.into())
}

/// Creates a device-bound UDP socket configured for address/port reuse and
/// single-stack IPv6.
fn datagram_socket(interface: &Interface, group: SocketAddr) -> io::Result<Socket> {
    let socket = Socket::new(
        Domain::for_address(group),
        Type::DGRAM.cloexec(),
        Some(Protocol::UDP),
    )?;
    socket.set_reuse_address(true)?;
    socket.set_reuse_port(true)?;
    if group.is_ipv6() {
        socket.set_only_v6(true)?;
    }
    socket.bind_device(Some(interface.name.as_bytes()))?;
    Ok(socket)
}

/// Attaches `interface.index` as the IPv6 `scope_id` when `address` is IPv6.
fn scoped(address: SocketAddr, interface: &Interface) -> SocketAddr {
    match address {
        SocketAddr::V4(_) => address,
        SocketAddr::V6(address) => {
            SocketAddrV6::new(*address.ip(), address.port(), 0, interface.index).into()
        }
    }
}

/// Opens a device-bound TCP listener on `port` of `interface` for `family`.
///
/// # Errors
///
/// Returns an [`io::Error`] if `port` is already bound or `interface` cannot
/// bind `family`.
pub(crate) fn listener(
    interface: &Interface,
    family: IpAddr,
    port: u16,
) -> io::Result<TcpListener> {
    let address = SocketAddr::new(family, port);
    let socket = Socket::new(
        Domain::for_address(address),
        Type::STREAM.cloexec(),
        Some(Protocol::TCP),
    )?;
    socket.set_reuse_address(true)?;
    if family.is_ipv6() {
        socket.set_only_v6(true)?;
    }
    socket.bind_device(Some(interface.name.as_bytes()))?;
    socket.bind(&address.into())?;
    socket.listen(16)?;
    socket.set_nonblocking(true)?;
    TcpListener::from_std(socket.into())
}
