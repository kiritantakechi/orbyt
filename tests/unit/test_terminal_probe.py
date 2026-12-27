"""Unit tests of the netprobe web terminal session client.

Exercises ``orbyt_tests.sandbox.netprobe.terminal`` against a local
HTTP server standing in for ``uhttpd``'s ubus JSON-RPC endpoint and
server-sent event stream.
"""

import base64
import json
import queue
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, cast, override

from orbyt_tests.sandbox.netprobe.terminal import (
    EVENT_STREAM,
    NULL_SESSION,
    TERMINAL_ACK,
    TERMINAL_OBJECT,
    UBUS_PATH,
    WebInterface,
    terminal,
)

if TYPE_CHECKING:
    from collections.abc import Callable

SESSION = "1" * 32
TERMINAL_ID = "ab" * 16
PROMPT = "root@router:~# "
WHOAMI = "uid-0-42\r\n"
# Output past what the probe acknowledges at once, in chunks of the
# daemon's size.
FLOOD = 3 * TERMINAL_ACK // 2
CHUNK = 4096
TIMEOUT = 10.0

type Event = tuple[str, dict[str, object]] | None


# Mutated across concurrent HTTP request and worker threads.
@dataclass(slots=True)
class Shell:
    """Simulated terminal session state and recorded RPC calls.

    ``answer`` emits output for each input line. A ``None`` item on
    ``events`` closes the SSE stream.
    """

    answer: Callable[[Shell, str], None]
    calls: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    events: queue.Queue[Event] = field(default_factory=queue.Queue)
    follower: str = ""
    end: int = 0
    acked: threading.Event = field(default_factory=threading.Event)
    # Guards calls, follower and end across HTTP and worker threads.
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def record_call(self, method: str, arguments: dict[str, object]) -> None:
        """Record one RPC ``method`` invocation thread-safely."""
        with self._lock:
            self.calls.append((method, arguments))

    def set_follower(self, authorization: str) -> None:
        """Record the SSE subscriber's ``Authorization`` header."""
        with self._lock:
            self.follower = authorization

    def current_end(self) -> int:
        """Return the total output byte offset queued so far."""
        with self._lock:
            return self.end

    def print(self, text: str) -> None:
        """Send ``text`` as the terminal's output, in chunks."""
        data = text.encode()
        with self._lock:
            for start in range(0, len(data), CHUNK):
                chunk = data[start : start + CHUNK]
                self.end += len(chunk)
                encoded = base64.b64encode(chunk).decode()
                self.events.put(("output", {"data": encoded, "end": self.end}))

    def methods(self, name: str) -> list[dict[str, object]]:
        """Return the arguments of each call of the method ``name``."""
        with self._lock:
            return [arguments for method, arguments in self.calls if method == name]


class Server(ThreadingHTTPServer):
    """The stand-in's web server, which serves one shell."""

    daemon_threads = True
    shell: Shell
    # Whether a subscription is answered with a stream.
    streams: bool = True


class Handler(BaseHTTPRequestHandler):
    """The web server's ubus endpoint, as uhttpd answers."""

    @property
    def stand_in(self) -> Server:
        """Return the server the request came to."""
        return cast("Server", self.server)

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep quiet: the tests read what the stand-in saw."""

    def do_POST(self) -> None:
        """Answer one JSON-RPC call."""
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        session, path, method, arguments = request["params"]
        shell = self.stand_in.shell
        result: list[object] = [0]
        if (path, method) == ("session", "login"):
            assert session == NULL_SESSION
            result = [0, {"ubus_rpc_session": SESSION}]
        else:
            assert (session, path) == (SESSION, TERMINAL_OBJECT)
            shell.record_call(method, arguments)
            if method == "open":
                result = [0, {"id": TERMINAL_ID}]
                shell.print(PROMPT)
            elif method == "input":
                typed = base64.b64decode(str(arguments["data"])).decode()
                shell.answer(shell, typed.removesuffix("\r"))
            elif method == "ack":
                shell.acked.set()
            elif method == "close":
                shell.events.put(None)
        body = json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self) -> None:
        """Stream a terminal's events, or refuse the subscription."""
        shell = self.stand_in.shell
        assert self.path == f"{UBUS_PATH}/subscribe/{TERMINAL_OBJECT}.{TERMINAL_ID}"
        shell.set_follower(self.headers["Authorization"])
        self.send_response(200)
        if not self.stand_in.streams:
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"code":-13,"message":"Permission denied"}')
            return
        self.send_header("Content-Type", EVENT_STREAM)
        self.end_headers()
        while (event := shell.events.get(timeout=TIMEOUT)) is not None:
            name, data = event
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()


def _session(
    shell: Shell,
    script: list[tuple[str, str]],
    until: str,
    *,
    hold: bool = False,
    streams: bool = True,
) -> dict[str, object]:
    """Hold a session with the stand-in; return what the probe saw."""
    server = Server(("127.0.0.1", 0), Handler)
    server.shell, server.streams = shell, streams
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    try:
        web = WebInterface("127.0.0.1", server.server_address[1])
        return terminal(web, script, until, hold=hold, timeout=TIMEOUT)
    finally:
        server.shutdown()
        server.server_close()


def _whoami(shell: Shell, line: str) -> None:
    """Echo the line, then print root's id and the prompt."""
    shell.print(f"{line}\r\n{WHOAMI}{PROMPT}")


def _flood(shell: Shell, line: str) -> None:
    """Print more than the probe acknowledges at once, then the end."""
    shell.print(f"{line}\r\n" + "x" * FLOOD + "flooded\r\n")


def _held(shell: Shell, line: str) -> None:
    """Flood, ping once the flood is out, and end once acknowledged."""

    def rest() -> None:
        shell.acked.wait(TIMEOUT)
        shell.print("flooded\r\n")

    shell.print(f"{line}\r\n" + "x" * FLOOD)
    shell.events.put(("ping", {"end": shell.current_end()}))
    threading.Thread(target=rest, daemon=True).start()


def _exits(shell: Shell, line: str) -> None:
    """Echo the line, then end as a shell that exits does."""
    shell.print(f"{line}\r\n")
    shell.events.put(("exit", {"code": 0}))
    shell.events.put(None)


def test_a_session_types_each_line_after_its_text() -> None:
    shell = Shell(_whoami)
    seen = _session(shell, [("root@", "id -u")], "uid-0-")
    assert seen == {
        "session": "reached",
        "printed": f"{PROMPT}id -u\r\n{WHOAMI}{PROMPT}",
        "id": TERMINAL_ID,
    }
    # Followed in the session the login gave, as the page follows; the
    # line typed with a carriage return; closed after.
    assert shell.follower == f"Bearer {SESSION}"
    assert shell.methods("open") == [{"rows": 24, "cols": 80}]
    typed = base64.b64encode(b"id -u\r").decode()
    assert shell.methods("input") == [{"id": TERMINAL_ID, "data": typed}]
    assert shell.methods("close") == [{"id": TERMINAL_ID}]


def test_a_session_acknowledges_output_as_the_page_does() -> None:
    shell = Shell(_flood)
    seen = _session(shell, [("root@", "flood")], "flooded")
    assert seen["session"] == "reached"
    # Once a window's worth was drawn: the chunk that ended past it.
    (ack,) = shell.methods("ack")
    assert ack["id"] == TERMINAL_ID
    assert TERMINAL_ACK <= int(str(ack["end"])) < TERMINAL_ACK + CHUNK


def test_a_held_session_releases_at_the_ping() -> None:
    shell = Shell(_held)
    seen = _session(shell, [("root@", "flood")], "flooded", hold=True)
    assert seen["session"] == "reached"
    held = len(PROMPT) + len("flood\r\n") + FLOOD
    assert seen["held"] == held
    # Nothing acknowledged before the ping, everything at it.
    assert shell.methods("ack") == [{"id": TERMINAL_ID, "end": held}]


def test_a_session_whose_shell_exits_is_told_apart() -> None:
    seen = _session(Shell(_exits), [("root@", "exit")], "never printed")
    assert (seen["session"], seen["code"]) == ("exited", 0)


def test_a_session_the_server_ends_is_told_apart() -> None:
    def ends(shell: Shell, line: str) -> None:
        shell.print(f"{line}\r\n")
        shell.events.put(None)

    seen = _session(Shell(ends), [("root@", "logout")], "never printed")
    assert seen["session"] == "closed"


def test_a_refused_subscription_is_no_session() -> None:
    shell = Shell(_whoami)
    seen = _session(shell, [], "anything", streams=False)
    assert seen["session"] == "refused"
    assert json.loads(str(seen["answer"]))["code"] == -13
    # The terminal opened is closed all the same.
    assert shell.methods("close") == [{"id": TERMINAL_ID}]
