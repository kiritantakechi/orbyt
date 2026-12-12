"""The DNS of the stand-in for Cloudflare, on the emulated internet.

Cloudflare answers for the zones of an account from the records its API
holds; so does this, for the account of
``orbyt_tests.sandbox.cloudflare``: A, AAAA and TXT queries, each
record's own content (a proxied record's too, where Cloudflare would
show its proxy), with no time to live, so that a resolver asks again
and sees what the API wrote last. A name the zones do not hold is
refused when it is under none of them, and does not exist otherwise.
It answers over UDP and over TCP, where each message goes after its
two-byte length and a connection may carry several (RFC 7766): the
ISP's resolver forwards the account's zone here over TCP what it was
asked over TCP, as Pebble asks. It runs as a daemon of the sandbox's
inet namespace (``python -m``).
"""

import argparse
import functools
import ipaddress
import socketserver
import struct
import threading
from pathlib import Path
from typing import TYPE_CHECKING, cast, override

from orbyt_tests.sandbox import cloudflare

if TYPE_CHECKING:
    import socket

    from orbyt_tests.sandbox.cloudflare import Account, RecordType

PORT = 53
# A message over TCP goes after its length.
LENGTH = struct.Struct("!H")
HEADER = struct.Struct("!HHHHHH")
QUESTION = struct.Struct("!HH")
ANSWER = struct.Struct("!HHHIH")
# The answer's name: a pointer to the question's, after the header.
QUESTION_NAME = 0xC000 | HEADER.size
TYPES: frozendict[int, RecordType] = frozendict({1: "A", 28: "AAAA", 16: "TXT"})
IN = 1
RESPONSE, AUTHORITATIVE, RECURSION_DESIRED = 0x8000, 0x0400, 0x0100
NAME_ERROR, REFUSED, NOT_IMPLEMENTED = 3, 5, 4
OPCODE = 0x7800
LABEL_LIMIT = 63
# A TXT record's content goes in strings of at most this many bytes.
STRING_LIMIT = 255


def _question(message: bytes) -> tuple[str, int, int, int]:
    """Return the name, type and class asked, and the question's end."""
    labels: list[str] = []
    offset = HEADER.size
    while length := message[offset]:
        if length > LABEL_LIMIT:
            msg = "a compressed name in a question"
            raise ValueError(msg)
        labels.append(message[offset + 1 : offset + 1 + length].decode("ascii"))
        offset += 1 + length
    kind, klass = cast("tuple[int, int]", QUESTION.unpack_from(message, offset + 1))
    return ".".join(labels).lower(), kind, klass, offset + 1 + QUESTION.size


def _data(kind: RecordType, content: str) -> bytes:
    """Return a record's content as its type sends it."""
    if kind == "TXT":
        text = content.encode()
        return b"".join(
            bytes([len(part)]) + part
            for part in (
                text[at : at + STRING_LIMIT]
                for at in range(0, max(len(text), 1), STRING_LIMIT)
            )
        )
    return ipaddress.ip_address(content).packed


def answer(state: Account, message: bytes) -> bytes:
    """Return the answer to the query ``message`` from the account."""
    ident, flags, questions, *_ = HEADER.unpack_from(message)
    echoed = RESPONSE | (flags & (OPCODE | RECURSION_DESIRED))

    def reply(
        code: int, end: int = HEADER.size, answers: bytes = b"", count: int = 0
    ) -> bytes:
        asked = 1 if end > HEADER.size else 0
        header = HEADER.pack(ident, echoed | code, asked, count, 0, 0)
        return header + message[HEADER.size : end] + answers

    if flags & OPCODE or questions != 1:
        return reply(NOT_IMPLEMENTED)
    name, kind, klass, end = _question(message)
    zones = [z for z in state.zones if name == z.name or name.endswith(f".{z.name}")]
    if not zones or klass != IN:
        return reply(REFUSED, end)
    held = [
        record
        for zone in zones
        for record in zone.records
        if record.name.lower() == name
    ]
    exists = held or any(name == zone.name for zone in zones)
    found = [record for record in held if record.type == TYPES.get(kind)]
    answers = b"".join(
        ANSWER.pack(QUESTION_NAME, kind, IN, 0, len(data)) + data
        for data in (_data(record.type, record.content) for record in found)
    )
    code = AUTHORITATIVE | (0 if exists else NAME_ERROR)
    return reply(code, end, answers, len(found))


class _Handler(socketserver.BaseRequestHandler):
    def __init__(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
    ) -> None:
        """Answer ``request`` for the account under ``root``."""
        self.root = root
        super().__init__(request, client_address, server)

    def answered(self, message: bytes) -> bytes | None:
        """Return the answer to ``message`` from the account now.

        None for what is not a query, which gets no answer.
        """
        try:
            return answer(cloudflare.account(self.root), message)
        except ValueError, IndexError, struct.error:
            return None


class _DatagramHandler(_Handler):
    @override
    def handle(self) -> None:
        """Answer the query of one datagram."""
        message, sock = cast("tuple[bytes, socket.socket]", self.request)
        if (reply := self.answered(message)) is not None:
            sock.sendto(reply, self.client_address)


class _StreamHandler(_Handler):
    @override
    def handle(self) -> None:
        """Answer a connection's queries, each after its length."""
        sock = cast("socket.socket", self.request)
        with sock.makefile("rb") as stream:
            while len(prefix := stream.read(LENGTH.size)) == LENGTH.size:
                (length,) = LENGTH.unpack(prefix)
                if (reply := self.answered(stream.read(length))) is None:
                    return
                sock.sendall(LENGTH.pack(len(reply)) + reply)


class _StreamServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(root: Path, address: str, port: int = PORT) -> None:
    """Serve the account under ``root`` on ``address``: UDP and TCP.

    The TCP socket listens before the UDP one is bound, which the
    sandbox waits for.
    """
    streams = _StreamServer(
        (address, port), functools.partial(_StreamHandler, root=root)
    )
    datagrams = socketserver.UDPServer(
        (address, port), functools.partial(_DatagramHandler, root=root)
    )
    with streams, datagrams:
        threading.Thread(target=streams.serve_forever, daemon=True).start()
        datagrams.serve_forever()


def main() -> None:
    """Command line: serve the account of a directory."""
    parser = argparse.ArgumentParser(
        prog="cloudflare-dns", description=__doc__.splitlines()[0]
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--address", required=True)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    serve(args.root, args.address, args.port)


if __name__ == "__main__":
    main()
