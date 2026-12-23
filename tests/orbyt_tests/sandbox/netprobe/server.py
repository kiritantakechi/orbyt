"""The probes' server, which reports what it sees of each flow.

It answers on port PORT of every address, IPv4 and IPv6:

- TCP: one JSON line with the peer's address and port, the MSS option of
  its SYN as it arrived and the time of the answer, then it closes; on
  HTTP_PORT the same as the body of an HTTP response, for clients that
  speak only HTTP (the router's uclient-fetch); on BULK_PORT as many
  bytes as the client's first line asks for, to any number of clients
  at once;
- UDP: a JSON datagram with the peer's address and port; a datagram
  ``big`` gets the same answer padded to BIG bytes, which the way back
  has to fragment;
- ESP (IP protocol 50, raw sockets, no xfrm): every packet is answered
  to its source with the same SPI and the next sequence number, the
  payload being the JSON of the source address.

UDP and ESP answer from the address they were sent to, as a reply must
to get back through a stateful NAT.
"""

import asyncio
import functools
import json
import socket
import struct
import time
from typing import TYPE_CHECKING, cast

from orbyt_tests.sandbox.netprobe import BULK_PORT, HTTP_PORT, TIMEOUT
from orbyt_tests.sandbox.netprobe.wire import (
    BULK_BLOCK,
    BULK_TIMEOUT,
    ESP_HEADER,
    esp_payload,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

BIG = 3000
# Linux's TCP_SAVE_SYN and TCP_SAVED_SYN (linux/tcp.h), which the socket
# module does not name: a listening socket keeps each SYN's headers,
# which the accepted socket returns, network header first. TCP_MAXSEG
# would give the MSS that the server sends with instead, the SYN's less
# the options of every segment (test-fidelity D1).
TCP_SAVE_SYN = 27
TCP_SAVED_SYN = 28
SAVED_SYN_SIZE = 512
IPV4 = 4
IPV6_HEADER = 40
TCP_HEADER = 20
TCP_END, TCP_NOP, TCP_MSS = 0, 1, 2
# A TCP option's kind and length, before its value.
TCP_OPTION_HEAD = 2
# Room for the packet information of a received datagram.
ANCILLARY = socket.CMSG_SPACE(64)


def _seen(address: str, port: int | None = None, **extra: int) -> bytes:
    fields = (
        {"address": address} if port is None else {"address": address, "port": port}
    )
    return json.dumps(fields | extra).encode()


def _syn_mss(headers: bytes) -> int:
    """Return the MSS option of a SYN from its headers as received.

    The headers are its network and TCP headers.
    """
    if headers[0] >> 4 == IPV4:
        tcp = headers[(headers[0] & 0x0F) * 4 :]
    elif headers[6] == socket.IPPROTO_TCP:  # IPv6, TCP its next header
        tcp = headers[IPV6_HEADER:]
    else:
        msg = "an IPv6 extension header before TCP"
        raise ValueError(msg)
    options = tcp[TCP_HEADER : (tcp[12] >> 4) * 4]
    while options and options[0] != TCP_END:
        if options[0] == TCP_NOP:
            options = options[1:]
            continue
        if len(options) < TCP_OPTION_HEAD or options[1] < TCP_OPTION_HEAD:
            break
        if options[0] == TCP_MSS:
            return int.from_bytes(options[2:4])
        options = options[options[1] :]
    msg = "a SYN without an MSS option"
    raise ValueError(msg)


def _peer(writer: asyncio.StreamWriter) -> bytes:
    """Return the answer to a TCP connection: its peer, now.

    The time, in nanoseconds of the clock the sandbox's namespaces
    share with the tests, tells the answer to a client's connection
    from one made before it, to a connection a proxy kept ready.
    """
    host, port = writer.get_extra_info("peername")[:2]
    sock = cast("socket.socket", writer.get_extra_info("socket"))
    syn = sock.getsockopt(socket.IPPROTO_TCP, TCP_SAVED_SYN, SAVED_SYN_SIZE)
    return _seen(host, port, mss=_syn_mss(syn), answered=time.time_ns())


async def _bounded(
    respond: Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]],
    limit: float,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Answer a connection with ``respond`` in ``limit``, then close it.

    A client that sends or reads nothing holds its handler no longer;
    the timeout reaches the server's log (python-style D4).
    """
    try:
        async with asyncio.timeout(limit):
            await respond(reader, writer)
            writer.close()
            await writer.wait_closed()
    finally:
        writer.close()


async def _tcp(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    del reader
    writer.write(_peer(writer) + b"\n")
    await writer.drain()


async def _http(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    method = (await reader.readline()).split(b" ", 1)[0]  # the request line
    while (await reader.readline()).strip():  # the headers
        pass
    body = _peer(writer)
    head = (
        "HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    )
    # A HEAD response has the GET's head and no body (RFC 9110, 9.3.2):
    # a health check that sends HEAD, then GET on the same connection,
    # reads the GET's.
    writer.write(head.encode() + (b"" if method == b"HEAD" else body))
    await writer.drain()


async def _bulk(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Send as many bytes as the client's first line asks for.

    A connection that asks for nothing gets nothing: a proxy's spare
    one, made ahead of the client it is kept for.
    """
    asked = (await reader.readline()).strip()
    left = int(asked) if asked.isdigit() else 0
    block = bytes(BULK_BLOCK)
    while left > 0:
        writer.write(block[:left])
        await writer.drain()
        left -= BULK_BLOCK


def _local(ancillary: list[tuple[int, int, bytes]]) -> str:
    """Return a datagram's destination, from its packet info."""
    for level, kind, data in ancillary:
        if (level, kind) == (socket.IPPROTO_IP, socket.IP_PKTINFO):
            return socket.inet_ntop(
                socket.AF_INET, data[8:12]
            )  # ipi_addr, the destination
        if (level, kind) == (socket.IPPROTO_IPV6, socket.IPV6_PKTINFO):
            return socket.inet_ntop(socket.AF_INET6, data[:16])
    msg = "a datagram without packet information"
    raise ValueError(msg)


def _from(family: socket.AddressFamily, local: str) -> list[tuple[int, int, bytes]]:
    """Return the packet info that sends a reply from ``local``."""
    if family == socket.AF_INET:
        info = struct.pack("=i4s4s", 0, socket.inet_aton(local), bytes(4))
        return [(socket.IPPROTO_IP, socket.IP_PKTINFO, info)]
    info = socket.inet_pton(socket.AF_INET6, local) + struct.pack("=i", 0)
    return [(socket.IPPROTO_IPV6, socket.IPV6_PKTINFO, info)]


def _listening(family: socket.AddressFamily, port: int) -> socket.socket:
    """Return a TCP socket listening on every address of ``family``.

    The socket keeps each SYN. It keeps them from before it listens, so
    that no connection comes without.
    """
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if family == socket.AF_INET6:  # one socket per family, as start_server makes them
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    sock.setsockopt(socket.IPPROTO_TCP, TCP_SAVE_SYN, 1)
    sock.bind(("", port))
    sock.listen()
    sock.setblocking(False)  # noqa: FBT003 # the socket API's flag
    return sock


def _answering(
    family: socket.AddressFamily, kind: socket.SocketKind, port: int
) -> socket.socket:
    """Return a socket that learns where each datagram was sent.

    It answers from there. A host with several addresses would otherwise
    answer from its first one, and a stateful firewall on the way back
    rightly takes that for another flow.
    """
    raw = kind == socket.SOCK_RAW
    sock = socket.socket(family, kind, socket.IPPROTO_ESP if raw else 0)
    if family == socket.AF_INET:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_PKTINFO, 1)
    else:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_RECVPKTINFO, 1)
        if not raw:  # one socket per family, as start_server does
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    if not raw:
        sock.bind(("", port))
    sock.setblocking(False)  # noqa: FBT003 # the socket API's flag
    return sock


def _udp_reply(sock: socket.socket) -> None:
    data, ancillary, _, peer = sock.recvmsg(65535, ANCILLARY)
    answer = _seen(peer[0], peer[1])
    if data.strip() == b"big":
        answer = answer.ljust(BIG)
    sock.sendmsg([answer], _from(sock.family, _local(ancillary)), 0, peer)


def _esp_reply(sock: socket.socket) -> None:
    packet, ancillary, _, peer = sock.recvmsg(65535, ANCILLARY)
    packet = esp_payload(sock, packet)
    if len(packet) >= ESP_HEADER.size:
        spi, sequence = ESP_HEADER.unpack_from(packet)
        reply = ESP_HEADER.pack(spi, sequence + 1) + _seen(peer[0])
        sock.sendmsg([reply], _from(sock.family, _local(ancillary)), 0, peer)


async def serve(port: int) -> None:
    """Answer TCP, UDP and ESP on every address until cancelled."""
    loop = asyncio.get_running_loop()
    families = (socket.AF_INET, socket.AF_INET6)
    servers = [
        await asyncio.start_server(
            functools.partial(_bounded, respond, limit),
            sock=_listening(family, listen_port),
        )
        for respond, listen_port, limit in (
            (_tcp, port, TIMEOUT),
            (_http, HTTP_PORT, TIMEOUT),
            (_bulk, BULK_PORT, BULK_TIMEOUT),
        )
        for family in families
    ]
    for family in families:
        udp = _answering(family, socket.SOCK_DGRAM, port)
        loop.add_reader(udp, _udp_reply, udp)
        esp = _answering(family, socket.SOCK_RAW, 0)
        loop.add_reader(esp, _esp_reply, esp)
    # One server's failure ends the others, and the probe with them.
    async with asyncio.TaskGroup() as group:
        for server in servers:
            group.create_task(server.serve_forever())
