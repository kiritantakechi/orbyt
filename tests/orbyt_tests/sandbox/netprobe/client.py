"""The clients of the probes' server, and of any other.

``tcp``, ``udp`` and ``esp`` return what the server saw, and ``mptcp``
how long the connection took too; ``download``
how many bytes came of those it asked the server for; ``connect``
whether any TCP server accepted a connection, refused it or never
answered; ``greeting`` the first line a TCP server that speaks first
sends (SSH's banner); ``http`` what a web server answers a ``GET`` for a
name; ``tls`` whether a TLS server's certificate verifies against a root
for a name, with the certificate's serial and the status of a ``GET``;
``stun`` the address and port a DERP server's STUN saw a request from;
``listen`` the first datagram it receives;
``send`` the port it sent from; ``flows`` how many new UDP flows it
started, one datagram each, at a steady rate, from fresh source ports or
from a pool of them in turn.
"""

import ipaddress
import json
import secrets
import socket
import ssl
import struct
import time
import zlib
from typing import cast

from orbyt_tests.sandbox.netprobe import BULK_PORT, TIMEOUT, Seen
from orbyt_tests.sandbox.netprobe.wire import (
    BULK_BLOCK,
    BULK_TIMEOUT,
    ESP_HEADER,
    esp_payload,
    family_of,
)

# The first source port of a pool of them (``flows --sources``), below
# the kernel's ephemeral ports (32768-60999).
FLOW_SOURCE_BASE = 20000
# Multipath TCP as Linux numbers it: uv's Python is built with headers
# older than the name.
IPPROTO_MPTCP = 262
# Byte size and offset of tcpi_total_retrans in Linux struct tcp_info.
TCP_INFO_SIZE = 104
TCP_TOTAL_RETRANS_OFFSET = 100
# STUN (RFC 5389): the magic cookie, a request's header, the attribute
# that names its software and the fingerprint that ends it, and an
# answer with one attribute, an IPv4 XOR-MAPPED-ADDRESS.
STUN_COOKIE = 0x2112A442
STUN_HEADER = struct.Struct("!HHI12s")
STUN_SOFTWARE = struct.pack("!HH8s", 0x8022, 8, b"tailnode")
STUN_FINGERPRINT = struct.Struct("!HHI")
STUN_FINGERPRINT_XOR = 0x5354554E
STUN_ANSWER = struct.Struct("!8x12s4xxxHI")


def _decode(data: bytes | str) -> Seen:
    return cast("Seen", json.loads(data))


def _total_retrans(sock: socket.socket) -> int:
    """Return ``tcpi_total_retrans`` from Linux ``TCP_INFO``."""
    info = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, TCP_INFO_SIZE)
    return int(struct.unpack_from("=I", info, TCP_TOTAL_RETRANS_OFFSET)[0])


def tcp(host: str, port: int) -> Seen:
    """Connect over TCP and return the server's flow observation."""
    with (
        socket.create_connection((host, port), timeout=TIMEOUT) as sock,
        sock.makefile(encoding="utf-8") as stream,
    ):
        return _decode(stream.readline())


def mptcp(host: str, port: int) -> Seen:
    """Connect using Multipath TCP and return the flow observation.

    Include elapsed connection setup ``seconds`` and
    ``tcpi_total_retrans`` from ``TCP_INFO``.
    """
    with socket.socket(family_of(host), socket.SOCK_STREAM, IPPROTO_MPTCP) as sock:
        sock.settimeout(TIMEOUT)
        start = time.monotonic()
        sock.connect((host, port))
        seconds = time.monotonic() - start
        retrans = _total_retrans(sock)
        with sock.makefile(encoding="utf-8") as stream:
            return {
                **_decode(stream.readline()),
                "seconds": seconds,
                "tcpi_total_retrans": retrans,
            }


def download(host: str, size: int, *, bind: str = "") -> Seen:
    """Request ``size`` bytes from the bulk server and count bytes.

    Uses a single TCP connection bound to ``bind`` when specified.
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
    """Probe TCP ``port``: accepted, refused, or unanswered."""
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT):
            return {"connection": "accepted"}
    except ConnectionRefusedError:
        return {"connection": "refused"}
    except TimeoutError:
        return {"connection": "unanswered"}


def greeting(host: str, port: int) -> Seen:
    """Connect and return the initial banner line sent by the server."""
    with (
        socket.create_connection((host, port), timeout=TIMEOUT) as sock,
        sock.makefile(encoding="utf-8", errors="replace") as stream,
    ):
        line = stream.readline()
        return {"greeting": line.rstrip("\r\n")}


def http(host: str, port: int, *, name: str) -> Seen:
    """Ask the web server at ``host`` for ``name``.

    Return its answer's HTTP status and body. The name goes in the
    request alone, whatever ``host`` is called.
    """
    with (
        socket.create_connection((host, port), timeout=TIMEOUT) as sock,
        sock.makefile("rb") as stream,
    ):
        sock.sendall(f"GET / HTTP/1.0\r\nHost: {name}\r\n\r\n".encode())
        head, _, body = stream.read().partition(b"\r\n\r\n")
    return {"status": int(head.split()[1]), "body": body.decode()}


def tls(host: str, port: int, *, name: str, root: str, path: str = "/") -> Seen:
    """Verify an HTTPS server at ``host`` for ``name`` against ``root``.

    Return verification status, certificate serial, DNS SANs, and HTTP
    status of ``GET path``, or the failure reason when verification or
    connection fails.
    """
    context = ssl.create_default_context(cafile=root)
    try:
        with (
            socket.create_connection((host, port), timeout=TIMEOUT) as connection,
            context.wrap_socket(connection, server_hostname=name) as secured,
            secured.makefile("rb") as stream,
        ):
            certificate = secured.getpeercert() or {}
            request = f"GET {path} HTTP/1.0\r\nHost: {name}\r\n\r\n"
            secured.sendall(request.encode())
            answer = stream.readline()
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


def stun(host: str, port: int) -> Seen:
    """Return the address and port a DERP server's STUN sees.

    The request is a Tailscale client's, the only ones derper answers:
    it names their software and ends in a fingerprint.
    """
    transaction = secrets.token_bytes(12)
    request = (
        STUN_HEADER.pack(
            1, len(STUN_SOFTWARE) + STUN_FINGERPRINT.size, STUN_COOKIE, transaction
        )
        + STUN_SOFTWARE
    )
    fingerprint = zlib.crc32(request) ^ STUN_FINGERPRINT_XOR
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.connect((host, port))
        sock.send(request + STUN_FINGERPRINT.pack(0x8028, 4, fingerprint))
        echoed, seen_port, address = STUN_ANSWER.unpack(sock.recv(65535))
    if echoed != transaction:
        msg = "the answer is to another request"
        raise ValueError(msg)
    return {
        "address": str(ipaddress.IPv4Address(address ^ STUN_COOKIE)),
        "port": seen_port ^ STUN_COOKIE >> 16,
    }


def udp(host: str, port: int, *, source_port: int = 0, big: bool = False) -> Seen:
    """Return what the server saw of a datagram from ``source_port``.

    ``size`` and ``from`` describe the answer: its length and its
    source.
    """
    with socket.socket(family_of(host), socket.SOCK_DGRAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.bind(("", source_port))
        sock.sendto(b"big" if big else b"whoami", (host, port))
        data, (source, *_) = sock.recvfrom(65535)
    return _decode(data) | {"size": len(data), "from": source}


def flows(  # noqa: PLR0913 # a probe's options
    host: str,
    port: int,
    *,
    rate: float,
    seconds: float,
    bind: str = "",
    sources: int = 0,
    size: int = 0,
) -> Seen:
    """Start ``rate`` new UDP flows a second for ``seconds``.

    Each flow is a datagram of at least ``size`` bytes from a socket at
    the address ``bind``. Every flow starts on its schedule, the flow
    after ``n`` of them ``n / rate`` seconds after the first, and one
    that falls behind starts as soon as it can, so their number is
    ``rate * seconds`` however busy the host. Each flow has a fresh
    source port, or with ``sources`` one of that many in turn, each time
    to the next destination port: every flow is still a new five-tuple,
    and an endpoint-independent NAT maps no more than ``sources`` ports.
    """
    family = family_of(host)
    payload = b"whoami".ljust(size)
    start = time.monotonic()
    count = round(rate * seconds)
    for sent in range(count):
        time.sleep(max(0.0, start + sent / rate - time.monotonic()))
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            source, destination = 0, port
            if sources:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                source = FLOW_SOURCE_BASE + sent % sources
                destination = port + sent // sources
            sock.bind((bind, source))
            sock.sendto(payload, (host, destination))
    return {"sent": count}


def esp(host: str, spi: int) -> Seen:
    """Send one ESP packet with ``spi``; return what the server saw."""
    with socket.socket(family_of(host), socket.SOCK_RAW, socket.IPPROTO_ESP) as sock:
        sock.settimeout(TIMEOUT)
        sock.sendto(ESP_HEADER.pack(spi, 1) + b"whoami", (host, 0))
        while True:
            packet, (source, *_) = sock.recvfrom(65535)
            packet = esp_payload(sock, packet)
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
    with socket.socket(family_of(host), socket.SOCK_DGRAM) as sock:
        sock.bind((bind, 0))
        for _ in range(count):
            sock.sendto(payload.encode(), (host, port))
        return {"port": sock.getsockname()[1]}
