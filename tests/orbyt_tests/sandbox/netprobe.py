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
or from a pool of them in turn; ``terminal`` what a session of a web
terminal (ttyd) printed, each line typed once the text before it showed.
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
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator, Sequence
    from typing import BinaryIO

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
DNS_TYPES = frozendict({"A": 1, "AAAA": 28, "TXT": 16, "SRV": 33})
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
# A WebSocket's frames (RFC 6455): the opcodes, the final-fragment and
# mask bits, and the two lengths that announce a longer length field.
WS_CONTINUATION, WS_TEXT, WS_BINARY, WS_CLOSE, WS_PING, WS_PONG = 0, 1, 2, 8, 9, 10
WS_FIN = WS_MASKED = 0x80
WS_OPCODE, WS_LENGTH = 0x0F, 0x7F
WS_LENGTH_16, WS_LENGTH_64 = 126, 127
WS_SWITCHING = 101
# ttyd's protocol on its WebSocket: the subprotocol's name, and the
# first byte of a message, which says what the rest is. The server's
# "0" is the terminal's output, the client's "0" its input.
TTYD_PROTOCOL = "tty"
TTYD_DATA = b"0"
TERMINAL_PORT = 7681
TERMINAL_TIMEOUT = 60.0

type Seen = dict[str, object]
# A command line argument: its name or flag, and the keywords of
# add_argument.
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

    An address, TXT strings joined, or an SRV record's target and port
    as ``target:port``.
    """
    data = message[offset : offset + length]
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


def resolve(
    name: str, server: str, kind: str, *, port: int = 53, tcp: bool = False
) -> Seen:
    """Ask ``server`` for the ``kind`` records of ``name``.

    Over UDP, or TCP with ``tcp``. Return the rcode and answers.
    """
    ident = os.getpid() & 0xFFFF
    question = b"".join(
        bytes([len(label)]) + label.encode() for label in name.split(".")
    )
    query = DNS_HEADER.pack(ident, 0x0100, 1, 0, 0, 0) + question + b"\0"
    query += struct.pack("!HH", DNS_TYPES[kind], 1)
    if tcp:
        message = _exchange_tcp(query, (server, port))
    else:
        with socket.socket(_family(server), socket.SOCK_DGRAM) as sock:
            sock.settimeout(RESOLVE_WAIT)
            message = _exchange(sock, query, (server, port))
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
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, interface.encode())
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


def _ws_frame(opcode: int, payload: bytes) -> bytes:
    """Return a client's frame: one fragment, masked."""
    mask = os.urandom(4)
    size = len(payload)
    if size < WS_LENGTH_16:
        length = bytes([WS_MASKED | size])
    elif size < 1 << 16:
        length = bytes([WS_MASKED | WS_LENGTH_16]) + size.to_bytes(2)
    else:
        length = bytes([WS_MASKED | WS_LENGTH_64]) + size.to_bytes(8)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return bytes([WS_FIN | opcode]) + length + mask + masked


def _ws_read(stream: BinaryIO) -> tuple[int, bool, bytes]:
    """Read a server's frame: its opcode, whether final, its data."""
    head = stream.read(2)
    if len(head) < len(b"12"):
        raise EOFError
    size = head[1] & WS_LENGTH
    if size == WS_LENGTH_16:
        size = int.from_bytes(stream.read(2))
    elif size == WS_LENGTH_64:
        size = int.from_bytes(stream.read(8))
    return head[0] & WS_OPCODE, bool(head[0] & WS_FIN), stream.read(size)


def _ws_open(sock: socket.socket, token: str) -> BinaryIO | str:
    """Upgrade a connection to ttyd's WebSocket and open the session.

    Return the stream to read frames from, or the status of a server
    that refused the upgrade.
    """
    peer = sock.getpeername()
    host = f"{peer[0]}:{peer[1]}" if isinstance(peer, tuple) else "localhost"
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall(
        (
            f"GET /ws HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Protocol: {TTYD_PROTOCOL}\r\n\r\n"
        ).encode()
    )
    stream = sock.makefile("rb")
    status = stream.readline().split()
    while stream.readline().strip():  # the response's headers
        pass
    if len(status) < len(b"12") or int(status[1]) != WS_SWITCHING:
        return status[1].decode() if len(status) > 1 else ""
    opening = {"AuthToken": token, "columns": 80, "rows": 24}
    sock.sendall(_ws_frame(WS_BINARY, json.dumps(opening).encode()))
    return stream


def _ws_output(sock: socket.socket, stream: BinaryIO) -> Iterator[bytes]:
    """Yield what a ttyd session prints, until the server closes it.

    Each frame read yields its output, empty for a frame that carries
    none. Pings are answered, as a browser answers them: ttyd closes a
    session that does not.
    """
    output = False  # whether the message being read is output
    while True:
        try:
            opcode, final, data = _ws_read(stream)
        except EOFError, ConnectionError:
            return
        if opcode == WS_CLOSE:
            return
        printed = b""
        if opcode == WS_PING:
            sock.sendall(_ws_frame(WS_PONG, data))
        elif opcode in {WS_TEXT, WS_BINARY}:
            output = data[:1] == TTYD_DATA
            printed = data[1:] if output else b""
            output = output and not final
        elif opcode == WS_CONTINUATION and output:
            printed, output = data, not final
        yield printed


def terminal_session(
    sock: socket.socket,
    script: Sequence[tuple[str, str]],
    until: str,
    *,
    token: str = "",
    timeout: float = TERMINAL_TIMEOUT,
) -> Seen:
    """Hold a ttyd session on a connected socket.

    ``script`` is what to type: each line goes, with a carriage return,
    once the text before it has shown in what the terminal printed since
    the line before. The session ends when ``until`` has shown
    ("reached"), when the server closes it ("closed"), or after
    ``timeout`` ("timed out").
    """
    deadline = time.monotonic() + timeout
    sock.settimeout(timeout)
    stream = _ws_open(sock, token)
    if isinstance(stream, str):
        return {"session": "refused", "status": stream}
    steps = list(script)
    printed = b""
    since = 0  # where in ``printed`` the line last typed left it
    session = "closed"
    try:
        for more in _ws_output(sock, stream):
            printed += more
            if until.encode() in printed:
                session = "reached"
                break
            while steps and steps[0][0].encode() in printed[since:]:
                typed = TTYD_DATA + steps.pop(0)[1].encode() + b"\r"
                sock.sendall(_ws_frame(WS_BINARY, typed))
                since = len(printed)
            sock.settimeout(max(deadline - time.monotonic(), 0.001))
    except TimeoutError:
        session = "timed out"
    return {"session": session, "printed": printed.decode(errors="replace")}


def terminal(
    host: str,
    port: int,
    script: Sequence[tuple[str, str]],
    until: str,
    *,
    timeout: float = TERMINAL_TIMEOUT,
) -> Seen:
    """Open a session of the web terminal at ``host``; type ``script``.

    A browser does the same: it loads the page, whose script asks
    ``/token`` for the session's token and opens the WebSocket. The
    page's status is returned with the session.
    """
    answers = []
    for path in ("/", "/token"):
        asked = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
        try:
            asked.request("GET", path)
            answer = asked.getresponse()
            answers.append((answer.status, answer.read()))
        finally:
            asked.close()
    token = json.loads(answers[1][1])["token"]
    with socket.create_connection((host, port), timeout=TIMEOUT) as sock:
        session = terminal_session(sock, script, until, token=token, timeout=timeout)
    return {"page": answers[0][0], **session}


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
        lambda a: terminal(a.host, a.port, a.type or (), a.until, timeout=a.timeout),
        host,
        ("--port", {"type": int, "default": TERMINAL_PORT}),
        ("--type", {"nargs": 2, "action": "append", "metavar": ("AFTER", "LINE")}),
        ("--until", {"required": True}),
        ("--timeout", {"type": float, "default": TERMINAL_TIMEOUT}),
    )
    args = parser.parse_args()
    if (result := args.run(args)) is not None:
        json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
