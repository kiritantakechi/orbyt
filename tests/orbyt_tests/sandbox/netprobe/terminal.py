"""A terminal of the web interface, used as its page uses it.

``terminal`` returns what the terminal printed, each line typed once the
text before it showed.
"""

import base64
import http.client
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.sandbox.netprobe import TIMEOUT, Seen

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from orbyt_tests.model.data import JSONObject

# The web interface's terminal (rust-daemons D3): its daemon's object,
# each terminal's below it, reached through the web server's ubus
# endpoint as the page reaches them.
TERMINAL_OBJECT = "orbyt.terminal"
UBUS_PATH = "/ubus"
# The session a call to that endpoint names before it has logged in:
# rpcd's null session, which may only log in.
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
    is once every line has gone, until the daemon's next ping.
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
            line = base64.b64encode(self.script.pop(0)[1].encode() + b"\r").decode()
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

    def ping(self, end: int) -> Seen:
        """Answer the daemon's ping, which says where the output is.

        The page acknowledges all output up to ``end``, what was lost
        on the way included; a typist that held its acknowledgements
        releases them, and says how much output came while it held
        them.
        """
        self.end = end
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
    acknowledgements releases them at the daemon's next ping, which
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
                seen.update(typist.ping(int(data["end"])))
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
