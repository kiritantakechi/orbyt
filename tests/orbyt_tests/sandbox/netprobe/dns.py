"""A DNS client: its queries and the answers it reads.

``resolve`` returns the answers of a DNS server, over UDP or TCP;
``discovery`` asks mDNS's responders with the same messages.
"""

import contextlib
import os
import socket
import struct
from typing import TYPE_CHECKING, cast

from orbyt_tests.sandbox.netprobe.wire import family_of

if TYPE_CHECKING:
    from orbyt_tests.sandbox.netprobe import Seen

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


def dns_query(name: str, kind: str, *, flags: int) -> bytes:
    """Return a DNS query for the ``kind`` records of ``name``."""
    question = b"".join(
        bytes([len(label)]) + label.encode() for label in name.split(".")
    )
    query = DNS_HEADER.pack(os.getpid() & 0xFFFF, flags, 1, 0, 0, 0)
    return query + question + b"\0" + struct.pack("!HH", DNS_TYPES[kind], 1)


def dns_answers(message: bytes, kind: str) -> Seen:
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
    query = dns_query(name, kind, flags=0x0100)
    if tcp:
        message = _exchange_tcp(query, (server, port))
    else:
        with socket.socket(family_of(server), socket.SOCK_DGRAM) as sock:
            sock.settimeout(RESOLVE_WAIT)
            message = _exchange(sock, query, (server, port))
    return dns_answers(message, kind)
