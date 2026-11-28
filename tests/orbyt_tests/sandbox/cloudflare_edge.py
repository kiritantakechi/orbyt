"""The stand-in for Cloudflare's edge, as far as a dial.

A tunnel's connector finds the edge by DNS and dials it, QUIC over UDP
or TLS over TCP at one port. This listens there, on the addresses the
ISP's resolver names for the edge, and appends each contact to
``contacts.jsonl`` under ``<root>``: who dialed which address, over
which transport, and what the first packet shows of the protocol, a QUIC
long header's version or a TLS ClientHello's server name. It answers
nothing: what follows a handshake is Cloudflare's own protocol
(cloudflare-tunnel D8), and a connector that gets no answer dials again.
The tests read the contacts. It runs as a daemon of the sandbox's inet
namespace (``python -m``).
"""

import argparse
import contextlib
import functools
import json
import socketserver
import struct
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast, override

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    import socket

PORT = 7844
CONTACTS = "contacts.jsonl"
# How long a TCP peer has to send its first record.
HELLO_WAIT = 5.0
# QUIC (RFC 8999): a long header's first bit, then its version.
QUIC_LONG_HEADER = 0x80
QUIC_VERSION = struct.Struct("!xI")
# TLS (RFC 8446): a handshake record that holds a ClientHello, whose
# extensions follow its version, random, session, cipher suites and
# compression methods.
TLS_RECORD = struct.Struct("!BHH")
TLS_HANDSHAKE, TLS_CLIENT_HELLO, TLS_SERVER_NAME = 22, 1, 0
TLS_HANDSHAKE_HEADER = 4
TLS_VERSION_AND_RANDOM = 2 + 32
TLS_EXTENSION = struct.Struct("!HH")
# A server name extension: its list's length, the name's type and
# length, then the name.
TLS_NAME = struct.Struct("!HBH")

_WRITING = threading.Lock()


class Contact(BaseModel):
    """A dial the edge got: its first datagram, or its first record.

    ``peer`` dialed the edge's address ``edge``. ``quic`` is the
    version of a QUIC long header, ``server_name`` the name a TLS
    ClientHello asks for; a packet that is neither has neither.
    """

    model_config = ConfigDict(frozen=True)

    peer: str
    edge: str
    transport: Literal["udp", "tcp"]
    quic: int | None = None
    server_name: str | None = None


def contacts(root: Path) -> list[Contact]:
    """Return the contacts the edge got, oldest first."""
    log = root / CONTACTS
    if not log.is_file():
        return []
    return [
        Contact.model_validate(json.loads(line))
        for line in log.read_text(encoding="utf-8").splitlines()
    ]


def forget(root: Path) -> None:
    """Empty the log of the contacts."""
    (root / CONTACTS).unlink(missing_ok=True)


def quic_version(datagram: bytes) -> int | None:
    """Return the version of a QUIC long header, if it is one."""
    if len(datagram) < QUIC_VERSION.size or not datagram[0] & QUIC_LONG_HEADER:
        return None
    return cast("tuple[int]", QUIC_VERSION.unpack_from(datagram))[0]


def server_name(record: bytes) -> str | None:
    """Return the server name a TLS ClientHello asks for, if any."""
    try:
        kind, _, _ = cast("tuple[int, int, int]", TLS_RECORD.unpack_from(record))
        if kind != TLS_HANDSHAKE or record[TLS_RECORD.size] != TLS_CLIENT_HELLO:
            return None
        offset = TLS_RECORD.size + TLS_HANDSHAKE_HEADER + TLS_VERSION_AND_RANDOM
        offset += 1 + record[offset]  # the session
        offset += 2 + int.from_bytes(record[offset : offset + 2])  # cipher suites
        offset += 1 + record[offset]  # compression methods
        end = offset + 2 + int.from_bytes(record[offset : offset + 2])
        offset += 2
        while offset < end:
            extension, length = cast(
                "tuple[int, int]", TLS_EXTENSION.unpack_from(record, offset)
            )
            offset += TLS_EXTENSION.size
            if extension == TLS_SERVER_NAME:
                _, _, size = cast(
                    "tuple[int, int, int]", TLS_NAME.unpack_from(record, offset)
                )
                name = record[offset + TLS_NAME.size : offset + TLS_NAME.size + size]
                return name.decode("ascii")
            offset += length
    except IndexError, struct.error, UnicodeDecodeError:
        return None
    return None


def _record(root: Path, contact: Contact) -> None:
    """Append ``contact`` to the log, whole."""
    with _WRITING, (root / CONTACTS).open("a", encoding="utf-8") as log:
        log.write(contact.model_dump_json() + "\n")


class _Datagrams(socketserver.BaseRequestHandler):
    def __init__(
        self,
        request: tuple[bytes, socket.socket],
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
    ) -> None:
        """Record ``request`` under ``root``."""
        self.root = root
        super().__init__(request, client_address, server)

    @override
    def handle(self) -> None:
        """Record one datagram, and answer nothing."""
        datagram, sock = cast("tuple[bytes, socket.socket]", self.request)
        _record(
            self.root,
            Contact(
                peer=self.client_address[0],
                edge=sock.getsockname()[0],
                transport="udp",
                quic=quic_version(datagram),
            ),
        )


class _Connections(socketserver.BaseRequestHandler):
    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
    ) -> None:
        """Record ``request`` under ``root``."""
        self.root = root
        super().__init__(request, client_address, server)

    @override
    def handle(self) -> None:
        """Record a connection's first record, and close it."""
        connection = cast("socket.socket", self.request)
        connection.settimeout(HELLO_WAIT)
        received = b""
        # A ClientHello may come in more than one segment: read the
        # record its header announces, or what came in time.
        with contextlib.suppress(OSError):
            while len(received) < TLS_RECORD.size or len(received) < (
                TLS_RECORD.size + int.from_bytes(received[3 : TLS_RECORD.size])
            ):
                data = connection.recv(65535)
                if not data:
                    break
                received += data
        _record(
            self.root,
            Contact(
                peer=self.client_address[0],
                edge=connection.getsockname()[0],
                transport="tcp",
                server_name=server_name(received),
            ),
        )


def serve(root: Path, addresses: list[str], port: int = PORT) -> None:
    """Record under ``root`` who dials ``addresses``, UDP and TCP."""
    root.mkdir(parents=True, exist_ok=True)
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with contextlib.ExitStack() as stack:
        servers: list[socketserver.BaseServer] = []
        for address in addresses:
            servers += [
                socketserver.UDPServer(
                    (address, port), functools.partial(_Datagrams, root=root)
                ),
                socketserver.ThreadingTCPServer(
                    (address, port), functools.partial(_Connections, root=root)
                ),
            ]
        threads = []
        for server in servers:
            stack.enter_context(server)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            threads.append(thread)
        for thread in threads:
            thread.join()


def main() -> None:
    """Command line: record the dials to the addresses given."""
    parser = argparse.ArgumentParser(
        prog="cloudflare-edge", description=__doc__.splitlines()[0]
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--address", action="append", required=True)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    serve(args.root, args.address, args.port)


if __name__ == "__main__":
    main()
