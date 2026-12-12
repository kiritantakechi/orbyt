"""Unit tests of the probe's web terminal session.

A stand-in for ttyd's side of the WebSocket, on a socket pair: the
handshake, the opening message, pings, output in fragments, input
(orbyt_tests.sandbox.netprobe.terminal_session).
"""

import base64
import contextlib
import hashlib
import json
import socket
import threading
from typing import TYPE_CHECKING, override

from orbyt_tests.sandbox.netprobe import (
    TTYD_DATA,
    TTYD_PROTOCOL,
    WS_BINARY,
    WS_CLOSE,
    WS_CONTINUATION,
    WS_FIN,
    WS_LENGTH,
    WS_LENGTH_16,
    WS_MASKED,
    WS_OPCODE,
    WS_PING,
    WS_PONG,
    terminal_session,
)

if TYPE_CHECKING:
    from typing import BinaryIO

# The GUID a server appends to a client's key (RFC 6455, 4.2.2).
ACCEPT_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TOKEN = "the-session-s-token"
PROMPT = "stand-in login: "
# More than a frame's short length holds, so the probe reads a length
# field too.
BANNER = "welcome " * 40
TIMEOUT = 10.0


def _frame(opcode: int, data: bytes, *, final: bool = True) -> bytes:
    """Return a server's frame: unmasked."""
    first = (WS_FIN if final else 0) | opcode
    if len(data) < WS_LENGTH_16:
        return bytes([first, len(data)]) + data
    return bytes([first, WS_LENGTH_16]) + len(data).to_bytes(2) + data


def _message(stream: BinaryIO) -> tuple[int, bytes]:
    """Read a client's frame; return its opcode and unmasked data."""
    head = stream.read(2)
    assert head[1] & WS_MASKED, "a client's frame is masked"
    size = head[1] & WS_LENGTH
    if size == WS_LENGTH_16:
        size = int.from_bytes(stream.read(2))
    mask = stream.read(4)
    data = bytes(byte ^ mask[index % 4] for index, byte in enumerate(stream.read(size)))
    return head[0] & WS_OPCODE, data


class Terminal(threading.Thread):
    """ttyd's side of one session, and what it saw of the client's."""

    def __init__(self, sock: socket.socket, *, accept: bool = True) -> None:
        """Serve ``sock``; refuse the upgrade unless ``accept``."""
        super().__init__(daemon=True)
        self.sock, self.accept = sock, accept
        self.request: dict[str, str] = {}
        self.opening: dict[str, object] = {}
        self.typed: list[str] = []
        self.ponged = b""

    @override
    def run(self) -> None:
        """Play the session through, then close it."""
        with self.sock, self.sock.makefile("rb") as stream:
            stream.readline()  # the request line
            while line := stream.readline().strip():
                name, value = line.decode().split(": ", 1)
                self.request[name] = value
            if not self.accept:
                self.sock.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                return
            digest = hashlib.sha1(  # noqa: S324 # the protocol's own
                (self.request["Sec-WebSocket-Key"] + ACCEPT_GUID).encode()
            ).digest()
            self.sock.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                    "Connection: Upgrade\r\nSec-WebSocket-Accept: "
                    f"{base64.b64encode(digest).decode()}\r\n\r\n"
                ).encode()
            )
            self.opening = json.loads(_message(stream)[1])
            # A ping before anything shows, a title the probe passes
            # over, and the prompt in two fragments.
            self.sock.sendall(_frame(WS_PING, b"alive?"))
            self.sock.sendall(_frame(WS_BINARY, b"1the window's title"))
            half = len(PROMPT) // 2
            self.sock.sendall(
                _frame(WS_BINARY, TTYD_DATA + PROMPT[:half].encode(), final=False)
            )
            self.sock.sendall(_frame(WS_CONTINUATION, PROMPT[half:].encode()))
            while len(self.typed) < len(b"12"):
                opcode, data = _message(stream)
                if opcode == WS_PONG:
                    self.ponged = data
                    continue
                self.typed.append(data.decode())
                answer = BANNER if len(self.typed) == 1 else "uid-0-42\r\n"
                self.sock.sendall(_frame(WS_BINARY, TTYD_DATA + answer.encode()))
            # The probe closes once it has seen what it waits for, which
            # may be before ttyd's close reaches it.
            with contextlib.suppress(BrokenPipeError):
                self.sock.sendall(_frame(WS_CLOSE, b""))


def _session(
    script: list[tuple[str, str]], until: str, *, accept: bool = True
) -> tuple[Terminal, dict[str, object]]:
    ours, theirs = socket.socketpair()
    server = Terminal(theirs, accept=accept)
    server.start()
    with ours:
        seen = terminal_session(ours, script, until, token=TOKEN, timeout=TIMEOUT)
    server.join(TIMEOUT)
    return server, seen


def test_a_session_types_each_line_after_its_text() -> None:
    server, seen = _session([("login: ", "root"), ("welcome", "id -u")], "uid-0-")
    assert seen["session"] == "reached"
    assert seen["printed"] == PROMPT + BANNER + "uid-0-42\r\n"
    # The handshake a browser sends, with ttyd's subprotocol and the
    # token in the opening message.
    assert server.request["Upgrade"] == "websocket"
    assert server.request["Sec-WebSocket-Protocol"] == TTYD_PROTOCOL
    assert server.opening["AuthToken"] == TOKEN
    # Input is ttyd's "0", the line and a carriage return.
    assert server.typed == ["0root\r", "0id -u\r"]
    assert server.ponged == b"alive?"


def test_a_session_the_server_closes_is_told_apart() -> None:
    _, seen = _session([("login: ", "root"), ("welcome", "id -u")], "never printed")
    assert seen["session"] == "closed"
    assert "uid-0-42" in str(seen["printed"])


def test_a_refused_upgrade_is_no_session() -> None:
    _, seen = _session([], "anything", accept=False)
    assert seen == {"session": "refused", "status": "403"}
