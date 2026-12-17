"""netprobe: the probes the tests run inside the sandbox's namespaces.

(r4s-ebpf-datapath D11)

``serve`` runs on the emulated internet and reports what it sees of a
flow, on port PORT of every address, IPv4 and IPv6:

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

Every other command is a client and prints one JSON object: ``tcp``,
``udp`` and ``esp`` what the server saw; ``download`` how many bytes
came of those it asked the server for; ``connect`` whether any TCP
server accepted a connection, refused it or never answered; ``greeting``
the first line a TCP server that speaks first sends (SSH's banner);
``tls`` whether a TLS server's certificate verifies against a root for
a name, with the certificate's serial and the status of a ``GET``;
``listen`` the first datagram it receives; ``send`` the port it sent
from; ``resolve`` the answers of a DNS server, over UDP or TCP;
``solicit-prefix`` what a
DHCPv6 server offers for prefix delegation; ``solicit-router`` that it
asked the routers on a link for an advertisement, as a host does when it
attaches; ``inject`` the size of the Ethernet frame it put on a segment,
bypassing routing (a spoofed packet); ``flows`` how many new UDP flows
it started, one datagram each, at a steady rate, from fresh source ports
or from a pool of them in turn; ``terminal`` what a terminal of the web
interface printed, each line typed once the text before it showed;
``mdns`` the records each mDNS responder on a link answers with;
``wsd`` the WS-Discovery endpoints that answer a probe, with what each
one's metadata names.
"""

import argparse
import asyncio
import base64
import contextlib
import functools
import http.client
import ipaddress
import json
import os
import socket
import ssl
import struct
import sys
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator, Sequence

    from orbyt_tests.model.data import JSONObject

PORT = 8007
HTTP_PORT = 80
BULK_PORT = 8008
BIG = 3000
TIMEOUT = 5.0
# A download's block, and how long one may take: megabytes through an
# emulated router.
BULK_BLOCK = 65536
BULK_TIMEOUT = 120.0
# The first source port of a pool of them (``flows --sources``), below
# the kernel's ephemeral ports (32768-60999).
FLOW_SOURCE_BASE = 20000
ESP_HEADER = struct.Struct("!II")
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
DNS_HEADER = struct.Struct("!HHHHHH")
# The length before each DNS message over TCP (RFC 1035, 4.2.2).
DNS_LENGTH = struct.Struct("!H")
DNS_TYPES = frozendict({"A": 1, "PTR": 12, "AAAA": 28, "TXT": 16, "SRV": 33})
DNS_OFFSET = 0x3FFF
# An SRV record's priority, weight and port, before its target.
DNS_SRV = struct.Struct("!HHH")
DNS_POINTER = 0xC0
RESOLVE_ATTEMPTS = 3
RESOLVE_WAIT = 2.0
DHCP6_SERVERS = "ff02::1:2"
ROUTERS = "ff02::2"
ROUTER_SOLICITATION = 133
DHCP6_OPTION = struct.Struct("!HH")
# DHCPv6 message types and options (RFC 8415), as far as a Solicit needs
# them.
SOLICIT, ADVERTISE = 1, 2
CLIENT_ID, ORO, ELAPSED_TIME, DNS_SERVERS, IA_PD, IA_PREFIX = 1, 6, 8, 23, 25, 26
# The web interface's terminal (rust-daemons D3): its daemon's object,
# each terminal's below it, reached through the web server's ubus
# endpoint as the page reaches them, in a session rpcd's null session
# logs in.
TERMINAL_OBJECT = "orbyt.terminal"
UBUS_PATH = "/ubus"
NULL_SESSION = "0" * 32
TERMINAL_SIZE = frozendict({"rows": 24, "cols": 80})
# Output drawn between two acknowledgements, as the page draws it.
TERMINAL_ACK = 64 * 1024
# How long a call through the web interface may take: LuCI's own limit
# (L.env.rpctimeout). An emulated uhttpd that streams a terminal's
# output answers one in seconds.
CALL_TIMEOUT = 20.0
TERMINAL_TIMEOUT = 60.0
EVENT_STREAM = "text/event-stream"
# WS-Discovery (rust-daemons D4): its group and port, its namespaces,
# and what a probe and a metadata request say.
WSD_GROUP = "239.255.255.250"
WSD_PORT = 3702
WSD_NAMESPACES = frozendict(
    {
        "soap": "http://www.w3.org/2003/05/soap-envelope",
        "wsa": "http://schemas.xmlsoap.org/ws/2004/08/addressing",
        "wsd": "http://schemas.xmlsoap.org/ws/2005/04/discovery",
        "wsdp": "http://schemas.xmlsoap.org/ws/2006/02/devprof",
        "pub": "http://schemas.microsoft.com/windows/pub/2005/07",
    }
)
WSD_DISCOVERY = "urn:schemas-xmlsoap-org:ws:2005:04:discovery"
WSD_ACTION = "http://schemas.xmlsoap.org/ws/2005/04/discovery/"
WSD_GET = "http://schemas.xmlsoap.org/ws/2004/09/transfer/Get"
WSD_ANONYMOUS = "http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous"
# WS-Discovery's datagrams go no further than the link; mDNS's carry
# its hop limit (RFC 6762 section 11).
WSD_HOPS = 1
# mDNS (rust-daemons D4): its group and port.
MDNS_GROUP = "224.0.0.251"
MDNS_PORT = 5353
MDNS_HOPS = 255

type Seen = dict[str, object]
# A command line argument: its name or flag, and the keywords of
# add_argument, which takes them as Any: a type, a default, an action.
type Argument = tuple[str, dict[str, Any]]


def _family(host: str) -> socket.AddressFamily:
    v6 = isinstance(ipaddress.ip_address(host), ipaddress.IPv6Address)
    return socket.AF_INET6 if v6 else socket.AF_INET


def _decode(data: bytes | str) -> Seen:
    return cast("Seen", json.loads(data))


def _seen(address: str, port: int | None = None, **extra: int) -> bytes:
    fields = (
        {"address": address} if port is None else {"address": address, "port": port}
    )
    return json.dumps(fields | extra).encode()


def _esp_payload(sock: socket.socket, packet: bytes) -> bytes:
    """Strip the header raw IPv4 sockets deliver (raw IPv6 has none)."""
    return packet[(packet[0] & 0x0F) * 4 :] if sock.family == socket.AF_INET else packet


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
    packet = _esp_payload(sock, packet)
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


def tcp(host: str, port: int) -> Seen:
    """Connect and return what the server saw."""
    with socket.create_connection((host, port), timeout=TIMEOUT) as sock:
        return _decode(sock.makefile().readline())


def download(host: str, size: int, *, bind: str = "") -> Seen:
    """Ask the server for ``size`` bytes; return how many came.

    One connection carries them, from the address ``bind`` where one is
    given.
    """
    source = (bind, 0) if bind else None
    with socket.create_connection(
        (host, BULK_PORT), timeout=TIMEOUT, source_address=source
    ) as sock:
        sock.settimeout(BULK_TIMEOUT)
        sock.sendall(f"{size}\n".encode())
        received = 0
        while block := sock.recv(BULK_BLOCK):
            received += len(block)
    return {"bytes": received}


def connect(host: str, port: int) -> Seen:
    """Connect to any TCP server; return whether it connected."""
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT):
            return {"connection": "accepted"}
    except ConnectionRefusedError:
        return {"connection": "refused"}
    except TimeoutError:
        return {"connection": "unanswered"}


def greeting(host: str, port: int) -> Seen:
    """Connect and return the first line the server sends.

    That is how a server that speaks first (SSH) behaves.
    """
    with socket.create_connection((host, port), timeout=TIMEOUT) as sock:
        line = sock.makefile(encoding="utf-8", errors="replace").readline()
        return {"greeting": line.rstrip("\r\n")}


def tls(host: str, port: int, *, name: str, root: str, path: str = "/") -> Seen:
    """Reach an HTTPS server at ``host`` by ``name``, as a browser does.

    The certificate is verified against the roots of the file ``root``
    alone, and for ``name``. Return whether it verified, and if so its
    serial, the names it holds and the status of a ``GET`` of ``path``;
    if not, or if no server answered, why.
    """
    context = ssl.create_default_context(cafile=root)
    try:
        with (
            socket.create_connection((host, port), timeout=TIMEOUT) as connection,
            context.wrap_socket(connection, server_hostname=name) as secured,
        ):
            certificate = secured.getpeercert() or {}
            request = f"GET {path} HTTP/1.0\r\nHost: {name}\r\n\r\n"
            secured.sendall(request.encode())
            answer = secured.makefile("rb").readline()
    except OSError as error:
        # A certificate that does not verify, or no server to ask.
        reason = getattr(error, "verify_message", "") or str(error)
        return {"verified": False, "reason": reason}
    if not answer:
        # A server that closed before it answered, as uhttpd can when
        # procd restarts it on a new certificate.
        return {"verified": False, "reason": "closed without an answer"}
    names = [
        value for kind, value in certificate.get("subjectAltName", ()) if kind == "DNS"
    ]
    return {
        "verified": True,
        "serial": certificate.get("serialNumber"),
        "names": names,
        "status": int(answer.split()[1]),
    }


def udp(host: str, port: int, *, source_port: int = 0, big: bool = False) -> Seen:
    """Return what the server saw of a datagram from ``source_port``.

    ``size`` and ``from`` describe the answer: its length and its
    source.
    """
    with socket.socket(_family(host), socket.SOCK_DGRAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.bind(("", source_port))
        sock.sendto(b"big" if big else b"whoami", (host, port))
        data, (source, *_) = sock.recvfrom(65535)
    return _decode(data) | {"size": len(data), "from": source}


def flows(
    host: str, port: int, *, rate: float, seconds: float, sources: int = 0
) -> Seen:
    """Start ``rate`` new UDP flows a second for ``seconds``.

    Each flow is a datagram from a socket. Every flow starts on its
    schedule, the flow after ``n`` of them ``n / rate`` seconds after
    the first, and one that falls behind starts as soon as it can, so
    their number is ``rate * seconds`` however busy the host. Each flow
    has a fresh source port, or with ``sources`` one of that many in
    turn, each time to the next destination port: every flow is still a
    new five-tuple, and an endpoint-independent NAT maps no more than
    ``sources`` ports.
    """
    family = _family(host)
    start = time.monotonic()
    count = round(rate * seconds)
    for sent in range(count):
        time.sleep(max(0.0, start + sent / rate - time.monotonic()))
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            destination = port
            if sources:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("", FLOW_SOURCE_BASE + sent % sources))
                destination = port + sent // sources
            sock.sendto(b"whoami", (host, destination))
    return {"sent": count}


def esp(host: str, spi: int) -> Seen:
    """Send one ESP packet with ``spi``; return what the server saw."""
    with socket.socket(_family(host), socket.SOCK_RAW, socket.IPPROTO_ESP) as sock:
        sock.settimeout(TIMEOUT)
        sock.sendto(ESP_HEADER.pack(spi, 1) + b"whoami", (host, 0))
        while True:
            packet, (source, *_) = sock.recvfrom(65535)
            packet = _esp_payload(sock, packet)
            if source == host and ESP_HEADER.unpack_from(packet) == (spi, 2):
                return _decode(packet[ESP_HEADER.size :])


def listen(port: int, *, ipv6: bool = False, timeout: float = TIMEOUT * 6) -> Seen:
    """Receive a datagram on ``port``; return its source and payload."""
    with socket.socket(
        socket.AF_INET6 if ipv6 else socket.AF_INET, socket.SOCK_DGRAM
    ) as sock:
        sock.settimeout(timeout)
        sock.bind(("", port))
        data, (host, source_port, *_) = sock.recvfrom(65535)
    return {"address": host, "port": source_port, "payload": data.decode()}


def send(host: str, port: int, payload: str, *, bind: str = "", count: int = 1) -> Seen:
    """Send ``count`` datagrams from address ``bind``; return the port.

    All of them leave from one local port, as one flow.
    """
    with socket.socket(_family(host), socket.SOCK_DGRAM) as sock:
        sock.bind((bind, 0))
        for _ in range(count):
            sock.sendto(payload.encode(), (host, port))
        return {"port": sock.getsockname()[1]}


def _checksum(data: bytes) -> int:
    """Return the Internet checksum (RFC 1071) of ``data``."""
    padded = data + b"\0" * (len(data) % 2)
    total = int(sum(struct.unpack(f"!{len(padded) // 2}H", padded)))
    total = (total >> 16) + (total & 0xFFFF)
    return ~(total + (total >> 16)) & 0xFFFF


def inject(interface: str, mac: str, source: str, destination: str, port: int) -> Seen:
    """Put an IPv4/UDP frame for ``destination`` on ``interface``.

    The frame is addressed to ``mac``.
    """
    addresses = socket.inet_aton(source) + socket.inet_aton(destination)
    payload = b"spoofed"
    udp_header = struct.pack("!HHHH", 40000, port, 8 + len(payload), 0)
    pseudo = addresses + struct.pack(
        "!BBH", 0, socket.IPPROTO_UDP, len(udp_header) + len(payload)
    )
    udp_header = udp_header[:6] + struct.pack(
        "!H", _checksum(pseudo + udp_header + payload)
    )
    header = struct.pack(
        "!BBHHHBBH", 0x45, 0, 20 + len(udp_header) + len(payload), 0, 0, 64, 17, 0
    )
    header = header[:10] + struct.pack("!H", _checksum(header + addresses)) + addresses
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as sock:
        sock.bind((interface, 0))
        frame = (
            bytes.fromhex(mac.replace(":", "")) + sock.getsockname()[4] + b"\x08\x00"
        )
        sent = sock.send(frame + header + udp_header + payload)
    return {"size": sent}


def _skip_name(message: bytes, offset: int) -> int:
    """Return the offset after a DNS name.

    A name is labels up to an empty one, or a pointer.
    """
    length = message[offset]
    if length == 0:
        return offset + 1
    if length >= DNS_POINTER:
        return offset + 2
    return _skip_name(message, offset + 1 + length)


def _exchange(sock: socket.socket, query: bytes, address: tuple[str, int]) -> bytes:
    """Send ``query`` and return the answer.

    The query is retried as a stub resolver does. dnsmasq, with
    strict-order, moves on to its next server only when a client asks
    again.
    """
    for _ in range(RESOLVE_ATTEMPTS - 1):
        sock.sendto(query, address)
        with contextlib.suppress(TimeoutError):
            return sock.recv(65535)
    sock.sendto(query, address)
    return sock.recv(65535)


def _name(message: bytes, offset: int) -> str:
    """Return the DNS name at ``offset``, its pointers followed."""
    labels: list[str] = []
    at = offset
    while length := message[at]:
        if length >= DNS_POINTER:
            at = int.from_bytes(message[at : at + 2]) & DNS_OFFSET
            continue
        labels.append(message[at + 1 : at + 1 + length].decode())
        at += 1 + length
    return ".".join(labels)


def _record_data(kind: str, message: bytes, offset: int, length: int) -> str:
    """Return a record's data as text.

    An address, a PTR record's name, TXT strings joined, or an SRV
    record's target and port as ``target:port``.
    """
    data = message[offset : offset + length]
    if kind == "PTR":
        return _name(message, offset)
    if kind == "SRV":
        _, _, port = cast("tuple[int, int, int]", DNS_SRV.unpack_from(data))
        return f"{_name(message, offset + DNS_SRV.size)}:{port}"
    if kind == "TXT":
        strings: list[bytes] = []
        at = 0
        while at < len(data):
            size = data[at]
            strings.append(data[at + 1 : at + 1 + size])
            at += 1 + size
        return b"".join(strings).decode()
    family = socket.AF_INET6 if kind == "AAAA" else socket.AF_INET
    return socket.inet_ntop(family, data)


def _receive(sock: socket.socket, size: int) -> bytes:
    """Return the next ``size`` bytes ``sock`` receives."""
    received = b""
    while len(received) < size:
        chunk = sock.recv(size - len(received))
        if not chunk:
            raise ConnectionResetError
        received += chunk
    return received


def _exchange_tcp(query: bytes, address: tuple[str, int]) -> bytes:
    """Send ``query`` over TCP and return the answer.

    Each message goes with its length before it.
    """
    timeout = RESOLVE_WAIT * RESOLVE_ATTEMPTS
    with socket.create_connection(address, timeout=timeout) as sock:
        sock.sendall(DNS_LENGTH.pack(len(query)) + query)
        (length,) = DNS_LENGTH.unpack(_receive(sock, DNS_LENGTH.size))
        return _receive(sock, length)


def _query(name: str, kind: str, *, flags: int) -> bytes:
    """Return a DNS query for the ``kind`` records of ``name``."""
    question = b"".join(
        bytes([len(label)]) + label.encode() for label in name.split(".")
    )
    query = DNS_HEADER.pack(os.getpid() & 0xFFFF, flags, 1, 0, 0, 0)
    return query + question + b"\0" + struct.pack("!HH", DNS_TYPES[kind], 1)


def _answers(message: bytes, kind: str) -> Seen:
    """Return a DNS answer's rcode and its ``kind`` records."""
    _, flags, questions, count, _, _ = DNS_HEADER.unpack_from(message)
    offset = DNS_HEADER.size
    for _ in range(questions):
        offset = _skip_name(message, offset) + 4
    answers = []
    for _ in range(count):
        offset = _skip_name(message, offset)
        kind_code, _, _, length = struct.unpack_from("!HHIH", message, offset)
        offset += 10
        if kind_code == DNS_TYPES[kind]:
            answers.append(_record_data(kind, message, offset, length))
        offset += length
    return {"rcode": flags & 0x0F, "answers": answers}


def resolve(
    name: str, server: str, kind: str, *, port: int = 53, tcp: bool = False
) -> Seen:
    """Ask ``server`` for the ``kind`` records of ``name``.

    Over UDP, or TCP with ``tcp``. Return the rcode and answers.
    """
    # Recursion desired, as a stub resolver asks.
    query = _query(name, kind, flags=0x0100)
    if tcp:
        message = _exchange_tcp(query, (server, port))
    else:
        with socket.socket(_family(server), socket.SOCK_DGRAM) as sock:
            sock.settimeout(RESOLVE_WAIT)
            message = _exchange(sock, query, (server, port))
    return _answers(message, kind)


def _dhcp6_options(data: bytes) -> dict[int, bytes]:
    options: dict[int, bytes] = {}
    offset = 0
    while offset + DHCP6_OPTION.size <= len(data):
        code, length = DHCP6_OPTION.unpack_from(data, offset)
        offset += DHCP6_OPTION.size
        options[code] = data[offset : offset + length]
        offset += length
    return options


def _dhcp6_option(code: int, data: bytes) -> bytes:
    return DHCP6_OPTION.pack(code, len(data)) + data


def solicit_prefix(interface: str) -> Seen:
    """Solicit a delegated prefix; return the first offer.

    The solicitation goes out on ``interface``.
    """
    duid = struct.pack("!HH6s", 3, 1, bytes.fromhex("020000000001"))  # DUID-LL, made up
    message = bytes([SOLICIT]) + os.urandom(3)
    message += _dhcp6_option(CLIENT_ID, duid)
    message += _dhcp6_option(ELAPSED_TIME, b"\0\0")
    message += _dhcp6_option(IA_PD, struct.pack("!III", 1, 0, 0))
    message += _dhcp6_option(ORO, struct.pack("!H", DNS_SERVERS))
    with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock:
        sock.settimeout(TIMEOUT * 2)
        sock.setsockopt(
            socket.IPPROTO_IP,
            socket.IP_MULTICAST_IF,
            struct.pack("@iii", 0, 0, socket.if_nametoindex(interface)),
        )
        sock.bind(("::", 546))
        sock.sendto(message, (DHCP6_SERVERS, 547, 0, socket.if_nametoindex(interface)))
        while (reply := sock.recv(65535))[:4] != bytes([ADVERTISE]) + message[1:4]:
            pass
    options = _dhcp6_options(reply[4:])
    prefix = _dhcp6_options(options[IA_PD][12:])[IA_PREFIX]
    servers = options.get(DNS_SERVERS, b"")
    return {
        "prefix": f"{ipaddress.IPv6Address(prefix[9:25])}/{prefix[8]}",
        "dns": [
            str(ipaddress.IPv6Address(servers[i : i + 16]))
            for i in range(0, len(servers), 16)
        ],
    }


def solicit_router(interface: str) -> Seen:
    """Send a Router Solicitation on ``interface`` (RFC 4861).

    A host does so when it attaches.
    """
    with socket.socket(socket.AF_INET6, socket.SOCK_RAW, socket.IPPROTO_ICMPV6) as sock:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 255)
        sock.sendto(
            bytes([ROUTER_SOLICITATION, 0, 0, 0, 0, 0, 0, 0]),
            (ROUTERS, 0, 0, socket.if_nametoindex(interface)),
        )
    return {"sent": ROUTERS}


@dataclass(frozen=True, slots=True)
class WebInterface:
    """The web interface at ``host``'s ``port``, in ``session``."""

    host: str
    port: int
    session: str = NULL_SESSION

    def call(
        self, path: str, method: str, arguments: dict[str, object]
    ) -> tuple[int, JSONObject]:
        """Call ``path``'s ``method`` through the web server's endpoint.

        Return ubus's status and the reply's data; a call the session
        may not make returns the endpoint's error code.
        """
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "call",
            "params": [self.session, path, method, arguments],
        }
        connection = http.client.HTTPConnection(
            self.host, self.port, timeout=CALL_TIMEOUT
        )
        try:
            connection.request(
                "POST",
                UBUS_PATH,
                body=json.dumps(request),
                headers={"Content-Type": "application/json"},
            )
            reply = json.loads(connection.getresponse().read())
        finally:
            connection.close()
        if "error" in reply:
            return int(reply["error"]["code"]), {}
        result = reply["result"]
        return int(result[0]), result[1] if len(result) > 1 else {}

    def follow(
        self, terminal_id: str
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        """Subscribe to a terminal as the page does, by a header."""
        connection = http.client.HTTPConnection(self.host, self.port, timeout=TIMEOUT)
        connection.request(
            "GET",
            f"{UBUS_PATH}/subscribe/{TERMINAL_OBJECT}.{terminal_id}",
            headers={"Authorization": f"Bearer {self.session}"},
        )
        return connection, connection.getresponse()


@dataclass(slots=True)
class Typist:
    """Types into a terminal as its output shows, as at the page.

    Each line of ``script`` goes, with a carriage return, once the
    text before it has shown in what the terminal printed since the
    line before. Output is acknowledged as the page acknowledges it,
    without waiting for the call, on ``acks``; with ``hold``, nothing
    is once every line has gone, until the daemon's heartbeat.
    """

    web: WebInterface
    terminal_id: str
    script: list[tuple[str, str]]
    hold: bool
    acks: ThreadPoolExecutor
    printed: bytes = b""
    since: int = 0  # where in ``printed`` the line last typed left it
    end: int = 0
    acked: int = 0
    holding: bool = False

    def output(self, data: bytes, end: int) -> None:
        """Take output that ends at ``end``, and answer it."""
        self.printed += data
        self.end = end
        while self.script and self.script[0][0].encode() in self.printed[self.since :]:
            line = self.script.pop(0)[1] + "\r"
            self.web.call(
                TERMINAL_OBJECT, "input", {"id": self.terminal_id, "data": line}
            )
            self.since = len(self.printed)
            self.holding = not self.script and self.hold
        if not self.holding and self.end - self.acked >= TERMINAL_ACK:
            self.acknowledge()

    def acknowledge(self) -> None:
        """Acknowledge all output so far, as the page does."""
        self.acked = self.end
        arguments: dict[str, object] = {"id": self.terminal_id, "end": self.end}
        self.acks.submit(self.web.call, TERMINAL_OBJECT, "ack", arguments)

    def heartbeat(self) -> Seen:
        """Answer the daemon's heartbeat as the page does.

        All output so far is acknowledged again, so one lost goes again;
        a typist that held its acknowledgements releases them, and says
        how much output came while it held them.
        """
        held = self.end - self.acked
        self.acknowledge()
        if not self.holding:
            return {}
        self.holding = False
        self.hold = False
        return {"held": held}


def _events(response: http.client.HTTPResponse) -> Iterator[tuple[str, JSONObject]]:
    """Yield a stream's server-sent events: each one's name and data.

    The stream ends when the server closes it.
    """
    fields: dict[str, str] = {}
    while line := response.readline():
        text = line.decode().rstrip("\r\n")
        if text:
            name, _, value = text.partition(":")
            fields[name] = value.lstrip()
            continue
        if "event" in fields and "data" in fields:
            yield fields["event"], json.loads(fields["data"])
        fields = {}


def _session(typist: Typist, until: str, timeout: float) -> Seen:
    """Follow a terminal as ``typist`` types; return what it printed.

    The session ends when ``until`` has shown ("reached"), when the
    shell exits ("exited", with its code), when the server ends the
    stream ("closed") or after ``timeout`` ("timed out"); a refused
    subscription is "refused". A typist that holds its
    acknowledgements releases them at the daemon's heartbeat, which
    comes only once no output has for its interval: what came until
    then is ``held``.
    """
    deadline = time.monotonic() + timeout
    connection, response = typist.web.follow(typist.terminal_id)
    seen: Seen = {"session": "timed out"}
    try:
        if not (response.getheader("Content-Type") or "").startswith(EVENT_STREAM):
            return {"session": "refused", "answer": response.read().decode()}
        events = _events(response)
        while (left := deadline - time.monotonic()) > 0:
            if connection.sock is not None:
                connection.sock.settimeout(left)
            try:
                name, data = next(events)
            except StopIteration:
                seen["session"] = "closed"
                break
            except TimeoutError:
                break
            if name == "exit":
                seen.update(session="exited", code=data["code"])
                break
            if name == "ping":
                seen.update(typist.heartbeat())
            if name == "output":
                typist.output(base64.b64decode(data["data"]), int(data["end"]))
                if until.encode() in typist.printed:
                    seen["session"] = "reached"
                    break
    finally:
        connection.close()
    return {**seen, "printed": typist.printed.decode(errors="replace")}


def terminal(
    web: WebInterface,
    script: Sequence[tuple[str, str]],
    until: str,
    *,
    hold: bool = False,
    timeout: float = TERMINAL_TIMEOUT,
) -> Seen:
    """Open a terminal of the web interface; type ``script`` into it.

    A browser does the same: it logs in to the web interface as root,
    whose password the image leaves empty, opens a terminal and follows
    it (``_session``). The terminal is closed after, as the page closes
    it when it goes; its id comes with what it printed.
    """
    status, login = web.call("session", "login", {"username": "root", "password": ""})
    if status != 0:
        return {"session": "refused", "login": status}
    web = WebInterface(web.host, web.port, str(login["ubus_rpc_session"]))
    status, opened = web.call(TERMINAL_OBJECT, "open", dict(TERMINAL_SIZE))
    if status != 0 or not opened.get("id"):
        return {"session": "refused", "open": status}
    terminal_id = str(opened["id"])
    try:
        with ThreadPoolExecutor(max_workers=1) as acks:
            typist = Typist(web, terminal_id, list(script), hold, acks)
            seen = _session(typist, until, timeout)
    finally:
        web.call(TERMINAL_OBJECT, "close", {"id": terminal_id})
    return {**seen, "id": terminal_id}


def _wsd_envelope(action: str, to: str, body: str) -> bytes:
    """Return a SOAP envelope of WS-Discovery's, with a new id."""
    namespaces = " ".join(
        f'xmlns:{prefix}="{uri}"' for prefix, uri in WSD_NAMESPACES.items()
    )
    return (
        f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope {namespaces}>'
        f"<soap:Header><wsa:To>{to}</wsa:To><wsa:Action>{action}</wsa:Action>"
        f"<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>"
        f"<wsa:ReplyTo><wsa:Address>{WSD_ANONYMOUS}</wsa:Address></wsa:ReplyTo>"
        f"</soap:Header><soap:Body>{body}</soap:Body></soap:Envelope>"
    ).encode()


def _wsd_metadata(xaddr: str, address: str) -> str | None:
    """Return the computer a WS-Discovery endpoint's metadata names."""
    url = urllib.parse.urlsplit(xaddr)
    connection = http.client.HTTPConnection(
        url.hostname or "", url.port or 80, timeout=TIMEOUT
    )
    try:
        connection.request(
            "POST",
            url.path,
            body=_wsd_envelope(WSD_GET, address, ""),
            headers={"Content-Type": "application/soap+xml"},
        )
        answer = connection.getresponse()
        # The router under test's answer, read in the sandbox.
        root = ET.fromstring(answer.read())  # noqa: S314
    finally:
        connection.close()
    computer = root.find(".//pub:Computer", dict(WSD_NAMESPACES))
    return computer.text if computer is not None else None


def _multicast(interface: str, hops: int) -> socket.socket:
    """Return a UDP socket that sends to groups on ``interface``."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(
        socket.IPPROTO_IP,
        socket.IP_MULTICAST_IF,
        struct.pack("@iii", 0, 0, socket.if_nametoindex(interface)),
    )
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, hops)
    return sock


def _datagrams(sock: socket.socket, timeout: float) -> Iterator[tuple[bytes, str]]:
    """Yield the datagrams ``sock`` gets in ``timeout``, and whence."""
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        sock.settimeout(left)
        try:
            data, sender = sock.recvfrom(65535)
        except TimeoutError:
            return
        yield data, str(sender[0])


def mdns(interface: str, name: str, kind: str, *, timeout: float = TIMEOUT) -> Seen:
    """Ask by mDNS on ``interface`` for ``name``'s ``kind`` records.

    The query is a one-shot one, from a port of its own, which each
    responder answers to that port (RFC 6762 section 6.7). Return the
    records that come within ``timeout``, by each responder's address.
    """
    found: dict[str, list[object]] = {}
    with _multicast(interface, MDNS_HOPS) as sock:
        sock.sendto(_query(name, kind, flags=0), (MDNS_GROUP, MDNS_PORT))
        for data, address in _datagrams(sock, timeout):
            answers = cast("list[object]", _answers(data, kind)["answers"])
            found.setdefault(address, []).extend(answers)
    return {"responders": found}


def _wsd_ask(
    interface: str, action: str, body: str, *, timeout: float
) -> dict[str, list[str]]:
    """Multicast a WS-Discovery request on ``interface``.

    Return the addresses each endpoint that matches within ``timeout``
    gives for its metadata, by the endpoint's own address, once though
    SOAP-over-UDP repeats its answer.
    """
    namespaces = dict(WSD_NAMESPACES)
    found: dict[str, list[str]] = {}
    with _multicast(interface, WSD_HOPS) as sock:
        sock.sendto(
            _wsd_envelope(WSD_ACTION + action, WSD_DISCOVERY, body),
            (WSD_GROUP, WSD_PORT),
        )
        for data, _ in _datagrams(sock, timeout):
            # The router under test's answer, read in the sandbox.
            root = ET.fromstring(data)  # noqa: S314
            for match in root.iterfind(f".//wsd:{action}Match", namespaces):
                address = match.findtext(
                    "wsa:EndpointReference/wsa:Address", "", namespaces
                )
                found[address] = match.findtext("wsd:XAddrs", "", namespaces).split()
    return found


def wsd(interface: str, types: str, *, timeout: float = TIMEOUT) -> Seen:
    """Probe for ``types`` on ``interface``, as Windows does.

    Return each endpoint that answers within ``timeout``: its address,
    where its metadata is, and the computer the metadata names. Where
    an endpoint's match leaves its metadata's addresses out, a Resolve
    asks for them, as Windows asks.
    """
    body = f"<wsd:Probe><wsd:Types>{types}</wsd:Types></wsd:Probe>"
    endpoints: list[Seen] = []
    for address, xaddrs in _wsd_ask(interface, "Probe", body, timeout=timeout).items():
        reference = f"<wsa:Address>{escape(address)}</wsa:Address>"
        resolve = f"<wsd:Resolve><wsa:EndpointReference>{reference}"
        resolve += "</wsa:EndpointReference></wsd:Resolve>"
        resolved = xaddrs or _wsd_ask(
            interface, "Resolve", resolve, timeout=timeout
        ).get(address, [])
        endpoints.append(
            {
                "address": address,
                "xaddrs": resolved,
                "computer": _wsd_metadata(resolved[0], address) if resolved else None,
            }
        )
    return {"endpoints": endpoints}


def main() -> None:
    """Command line: ``serve``, or one client probe printing JSON."""
    parser = argparse.ArgumentParser(
        prog="netprobe", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(required=True)

    def command(
        name: str,
        run: Callable[[argparse.Namespace], Seen | None],
        *arguments: Argument,
    ) -> None:
        sub = commands.add_parser(name)
        for flag, options in arguments:
            sub.add_argument(flag, **options)
        sub.set_defaults(run=run)

    host: Argument = ("host", {})
    port: Argument = ("--port", {"type": int, "default": PORT})
    command("serve", lambda a: asyncio.run(serve(a.port)), port)
    command("tcp", lambda a: tcp(a.host, a.port), host, port)
    command(
        "download",
        lambda a: download(a.host, a.bytes, bind=a.bind),
        host,
        ("--bytes", {"type": int, "required": True}),
        ("--bind", {"default": ""}),
    )
    command(
        "connect",
        lambda a: connect(a.host, a.port),
        host,
        ("--port", {"type": int, "required": True}),
    )
    command(
        "greeting",
        lambda a: greeting(a.host, a.port),
        host,
        ("--port", {"type": int, "required": True}),
    )
    command(
        "tls",
        lambda a: tls(a.host, a.port, name=a.name, root=a.root, path=a.path),
        host,
        ("--port", {"type": int, "default": 443}),
        ("--name", {"required": True}),
        ("--root", {"required": True}),
        ("--path", {"default": "/"}),
    )
    command(
        "udp",
        lambda a: udp(a.host, a.port, source_port=a.source_port, big=a.big),
        host,
        port,
        ("--source-port", {"type": int, "default": 0}),
        ("--big", {"action": "store_true"}),
    )
    command(
        "flows",
        lambda a: flows(
            a.host, a.port, rate=a.rate, seconds=a.seconds, sources=a.sources
        ),
        host,
        port,
        ("--rate", {"type": float, "required": True}),
        ("--seconds", {"type": float, "required": True}),
        ("--sources", {"type": int, "default": 0}),
    )
    command(
        "esp",
        lambda a: esp(a.host, a.spi),
        host,
        ("--spi", {"type": lambda value: int(value, 0), "default": 0x1000}),
    )
    command(
        "send",
        lambda a: send(a.host, a.port, a.payload, bind=a.bind, count=a.count),
        host,
        port,
        ("--payload", {"default": "hello"}),
        ("--bind", {"default": ""}),
        ("--count", {"type": int, "default": 1}),
    )
    command(
        "listen",
        lambda a: listen(a.port, ipv6=a.ipv6, timeout=a.timeout),
        ("--port", {"type": int, "required": True}),
        ("--ipv6", {"action": "store_true"}),
        ("--timeout", {"type": float, "default": TIMEOUT * 6}),
    )
    command(
        "resolve",
        lambda a: resolve(a.name, a.server, a.type, port=a.port, tcp=a.tcp),
        ("name", {}),
        ("--server", {"required": True}),
        ("--port", {"type": int, "default": 53}),
        ("--type", {"default": "A"}),
        ("--tcp", {"action": "store_true"}),
    )
    command("solicit-prefix", lambda a: solicit_prefix(a.interface), ("interface", {}))
    command("solicit-router", lambda a: solicit_router(a.interface), ("interface", {}))
    command(
        "inject",
        lambda a: inject(a.interface, a.mac, a.source, a.destination, a.port),
        ("interface", {}),
        ("--mac", {"required": True}),
        ("--source", {"required": True}),
        ("--destination", {"required": True}),
        ("--port", {"type": int, "required": True}),
    )
    command(
        "terminal",
        lambda a: terminal(
            WebInterface(a.host, a.port),
            a.type or (),
            a.until,
            hold=a.hold,
            timeout=a.timeout,
        ),
        host,
        ("--port", {"type": int, "default": HTTP_PORT}),
        ("--type", {"nargs": 2, "action": "append", "metavar": ("AFTER", "LINE")}),
        ("--until", {"required": True}),
        ("--hold", {"action": "store_true"}),
        ("--timeout", {"type": float, "default": TERMINAL_TIMEOUT}),
    )
    command(
        "mdns",
        lambda a: mdns(a.interface, a.name, a.type, timeout=a.timeout),
        ("interface", {}),
        ("name", {}),
        ("--type", {"default": "A"}),
        ("--timeout", {"type": float, "default": TIMEOUT}),
    )
    command(
        "wsd",
        lambda a: wsd(a.interface, a.types, timeout=a.timeout),
        ("interface", {}),
        ("--types", {"default": "wsdp:Device"}),
        ("--timeout", {"type": float, "default": TIMEOUT}),
    )
    args = parser.parse_args()
    if (result := args.run(args)) is not None:
        json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
