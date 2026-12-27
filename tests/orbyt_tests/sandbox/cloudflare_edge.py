"""Stand-in for the Cloudflare Tunnel edge up to the initial dial.

A tunnel connector resolves the edge over DNS and dials QUIC over UDP or
TLS over TCP on port 7844. This server listens on the edge addresses
configured in the ISP resolver and appends every incoming contact to
``contacts.jsonl`` under ``<root>``: client address, edge address,
transport, and either the QUIC long-header version or the TLS
ClientHello SNI. It sends no reply, so the connector keeps retrying its
handshake. Runs as a daemon in the sandbox ``inet`` namespace
(``python -m``).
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

from orbyt_tests.sandbox.rooted import RootedHandler

if TYPE_CHECKING:
    import socket

PORT = 7844
CONTACTS = "contacts.jsonl"
# Deadline for a TCP peer to transmit its initial TLS record.
HELLO_WAIT = 5.0
# QUIC (RFC 8999): fixed high bit of a long header, followed by version.
QUIC_LONG_HEADER = 0x80
QUIC_VERSION = struct.Struct("!xI")
# TLS (RFC 8446): handshake record carrying a ClientHello whose
# extensions follow version, random, session ID, cipher suites, and
# compression methods.
TLS_RECORD = struct.Struct("!BHH")
TLS_HANDSHAKE, TLS_CLIENT_HELLO, TLS_SERVER_NAME = 22, 1, 0
TLS_HANDSHAKE_HEADER = 4
TLS_VERSION_AND_RANDOM = 2 + 32
TLS_EXTENSION = struct.Struct("!HH")
# SNI extension payload: list length, name type, name length, then name.
TLS_NAME = struct.Struct("!HBH")


class Contact(BaseModel):
    """Initial UDP datagram or TCP record received at the edge.

    ``peer`` dialed ``edge`` over ``transport``. ``quic`` holds any QUIC
    long-header version and ``server_name`` holds any TLS ClientHello
    SNI; unrecognized packets leave both unset.
    """

    model_config = ConfigDict(frozen=True)

    peer: str
    edge: str
    transport: Literal["udp", "tcp"]
    quic: int | None = None
    server_name: str | None = None


def contacts(root: Path) -> list[Contact]:
    """Return recorded edge contacts under ``root``, oldest first."""
    log = root / CONTACTS
    if not log.is_file():
        return []
    return [
        Contact.model_validate(json.loads(line))
        for line in log.read_text(encoding="utf-8").splitlines()
    ]


def forget(root: Path) -> None:
    """Clear the contact log under ``root``."""
    (root / CONTACTS).unlink(missing_ok=True)


def quic_version(datagram: bytes) -> int | None:
    """Return the version from a QUIC long header, or None."""
    if len(datagram) < QUIC_VERSION.size or not datagram[0] & QUIC_LONG_HEADER:
        return None
    return cast("tuple[int]", QUIC_VERSION.unpack_from(datagram))[0]


def server_name(record: bytes) -> str | None:
    """Return the SNI hostname from a TLS ClientHello, or None."""
    try:
        kind, _, _ = cast("tuple[int, int, int]", TLS_RECORD.unpack_from(record))
        if kind != TLS_HANDSHAKE or record[TLS_RECORD.size] != TLS_CLIENT_HELLO:
            return None
        offset = TLS_RECORD.size + TLS_HANDSHAKE_HEADER + TLS_VERSION_AND_RANDOM
        offset += 1 + record[offset]  # session ID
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


def _record(root: Path, lock: threading.Lock, contact: Contact) -> None:
    """Append ``contact`` atomically as one JSONL line."""
    with lock, (root / CONTACTS).open("a", encoding="utf-8") as log:
        log.write(contact.model_dump_json() + "\n")


class _EdgeHandler(RootedHandler):
    def __init__(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
        lock: threading.Lock,
    ) -> None:
        """Bind ``root`` and ``lock`` for recording edge contacts."""
        self._lock = lock
        super().__init__(request, client_address, server, root=root)


class _Datagrams(_EdgeHandler):
    @override
    def handle(self) -> None:
        """Record one UDP datagram and send no response."""
        datagram, sock = cast("tuple[bytes, socket.socket]", self.request)
        _record(
            self.root,
            self._lock,
            Contact(
                peer=self.client_address[0],
                edge=sock.getsockname()[0],
                transport="udp",
                quic=quic_version(datagram),
            ),
        )


class _Connections(_EdgeHandler):
    @override
    def handle(self) -> None:
        """Record a connection's initial TLS record and close."""
        connection = cast("socket.socket", self.request)
        connection.settimeout(HELLO_WAIT)
        received = b""
        # Reassemble a ClientHello split across multiple TCP segments up
        # to the record length announced in the 5-byte TLS header.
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
            self._lock,
            Contact(
                peer=self.client_address[0],
                edge=connection.getsockname()[0],
                transport="tcp",
                server_name=server_name(received),
            ),
        )


class _StreamServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(root: Path, addresses: list[str], port: int = PORT) -> None:
    """Record UDP and TCP dials to ``addresses`` under ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()  # guards: whole JSONL lines appended to CONTACTS
    with contextlib.ExitStack() as stack:
        servers: list[socketserver.BaseServer] = []
        for address in addresses:
            servers.append(
                stack.enter_context(
                    socketserver.UDPServer(
                        (address, port),
                        functools.partial(_Datagrams, root=root, lock=lock),
                    )
                )
            )
            servers.append(
                stack.enter_context(
                    _StreamServer(
                        (address, port),
                        functools.partial(_Connections, root=root, lock=lock),
                    )
                )
            )
        threads = []
        for server in servers:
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
