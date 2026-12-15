//! Sockets on the LAN interface alone: bound to the device, joined to a
//! multicast group there, and sending multicast there.
//!
//! A datagram socket takes its group or its address, never every address:
//! another program's socket on the same port at an address of its own, as
//! honk's DNS listener on 127.0.0.1:5353, which shares its port with no
//! one, then binds whichever of the two comes first.

use std::{
    io,
    net::{IpAddr, SocketAddr, SocketAddrV6},
};

use compio::net::{TcpListener, UdpSocket};
use socket2::{Domain, InterfaceIndexOrAddress, Protocol, Socket, Type};

/// A network interface, by name and index.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Interface {
    /// Its name, which binding to it takes.
    pub(crate) name: String,
    /// Its index, which joining a group takes.
    pub(crate) index: u32,
}

impl Interface {
    /// The interface called `name`.
    ///
    /// # Errors
    ///
    /// When there is none.
    pub(crate) fn find(name: &str) -> io::Result<Self> {
        let probe = Socket::new(Domain::IPV4, Type::DGRAM, None)?;
        let index = rustix::net::netdevice::name_to_index(&probe, name)?;
        Ok(Self {
            name: name.to_owned(),
            index,
        })
    }
}

/// A UDP socket bound to `group` on `interface`, joined to it there, whose
/// multicast leaves by `interface` with `ttl` and does not loop back.
///
/// # Errors
///
/// When the socket cannot be made so, as when `interface` has no address of
/// `group`'s family.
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

/// A UDP socket bound to the address of `interface` that multicast to
/// `group` leaves from, on `group`'s port: where unicast to the sender of
/// that multicast comes.
///
/// # Errors
///
/// When `interface` has no such address, or the socket cannot be made.
pub(crate) fn unicast_socket(interface: &Interface, group: SocketAddr) -> io::Result<UdpSocket> {
    // A connected datagram socket sends nothing: connecting only finds the
    // route, and with it the address.
    let probe = datagram_socket(interface, group)?;
    probe.connect(&scoped(group, interface).into())?;
    let mut source = probe
        .local_addr()?
        .as_socket()
        .ok_or_else(|| io::Error::other("a datagram socket of no IP address"))?;
    source.set_port(group.port());
    let socket = datagram_socket(interface, group)?;
    socket.bind(&source.into())?;
    socket.set_nonblocking(true)?;
    UdpSocket::from_std(socket.into())
}

/// A blocking UDP socket on `interface` for `group`'s family alone, whose
/// port other sockets that allow it may share.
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

/// `address` on `interface`: an IPv6 address names its interface.
fn scoped(address: SocketAddr, interface: &Interface) -> SocketAddr {
    match address {
        SocketAddr::V4(_) => address,
        SocketAddr::V6(address) => {
            SocketAddrV6::new(*address.ip(), address.port(), 0, interface.index).into()
        }
    }
}

/// A TCP listener on `port` of `interface`, for `family`'s addresses.
///
/// # Errors
///
/// When the port is taken or the interface has no address of `family`.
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
