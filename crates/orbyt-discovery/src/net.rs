//! Sockets on the LAN interface alone: bound to the device, joined to a
//! multicast group there, and sending multicast there.

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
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

/// A UDP socket on `group`'s port of `interface`, joined to `group` there,
/// whose multicast leaves by `interface` with `ttl` and does not loop back.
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
    let socket = Socket::new(
        Domain::for_address(group),
        Type::DGRAM.cloexec(),
        Some(Protocol::UDP),
    )?;
    // Other responders on the router may share the port.
    socket.set_reuse_address(true)?;
    socket.set_reuse_port(true)?;
    socket.bind_device(Some(interface.name.as_bytes()))?;
    match group.ip() {
        IpAddr::V4(address) => {
            socket.set_multicast_all_v4(false)?;
            socket.bind(&SocketAddr::from((Ipv4Addr::UNSPECIFIED, group.port())).into())?;
            socket
                .join_multicast_v4_n(&address, &InterfaceIndexOrAddress::Index(interface.index))?;
            socket.set_multicast_loop_v4(false)?;
            socket.set_multicast_ttl_v4(ttl)?;
            socket.set_ttl_v4(ttl)?;
        }
        IpAddr::V6(address) => {
            socket.set_only_v6(true)?;
            socket.set_multicast_all_v6(false)?;
            socket.bind(&SocketAddr::from((Ipv6Addr::UNSPECIFIED, group.port())).into())?;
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
