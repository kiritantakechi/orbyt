"""The web interface's terminal, orbyt-terminal, on the router.

Its daemon as procd runs it, its terminals as ubus lists them, and
sessions from a LAN client as a browser holds them: logged in to the
web interface, through the web server's ubus endpoint
(rust-daemons D3).
"""

import http.client
import shlex
import subprocess
from contextlib import contextmanager
from typing import TYPE_CHECKING

from orbyt_tests.device.pages import ORBYT_TERMINAL
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.sandbox.netprobe import Seen
    from orbyt_tests.services.datapath import Online

SERVICE = "orbyt-terminal"
SIZE = frozendict({"rows": 24, "cols": 80})
# The start of root's prompt.
PROMPT = "root@"
# A line whose output its own echo does not hold: the user's id, and a
# sum the shell works out.
WHOAMI = "echo uid-$(id -u)-$((40 + 2))"
ROOT = "uid-0-42"
# How long a session may take, the shell's start under emulation in it,
# and how long the daemon may take to be there again.
SESSION_TIMEOUT = 150.0
SERVED_TIMEOUT = 120
# The web server's port, and how long it may take to answer a
# subscription.
HTTP_PORT = 80
FOLLOW_TIMEOUT = 30


def daemon(router: Router) -> int | None:
    """Return the daemon's process id, if it runs."""
    pids = router.pids(SERVICE)
    return next(iter(pids.values()), None)


def terminals(router: Router) -> set[str]:
    """Return the ids of the terminals the daemon runs."""
    listed = router.try_run(f"ubus list {shlex.quote(ORBYT_TERMINAL + '.*')}") or ""
    return {path.removeprefix(f"{ORBYT_TERMINAL}.") for path in listed.split()}


def _children(router: Router, pids: set[int]) -> set[int]:
    """Return the children of the router's processes ``pids``."""
    return {
        int(child)
        for pid in pids
        for child in router.run(f"pgrep -P {pid} || true").split()
    }


def shells(router: Router) -> set[int]:
    """Return the processes of the terminals' shells.

    Each is the daemon's child, login, which runs the shell as its own.
    """
    pid = daemon(router)
    logins: set[int] = _children(router, {pid}) if pid is not None else set()
    return logins | _children(router, logins)


def running(router: Router, pids: set[int]) -> set[int]:
    """Return which of the router's processes ``pids`` still run."""
    return {pid for pid in pids if router.returncode(f"kill -0 {pid}") == 0}


def session(
    client: Netns,
    address: str,
    typed: Sequence[tuple[str, str]],
    reached: str,
    *,
    hold: bool = False,
) -> Seen:
    """Hold a session from ``client``; return what the probe saw.

    Each of ``typed`` is a text to wait for and the line to type then;
    the session ends once ``reached`` has been printed. With ``hold``,
    the session acknowledges no output once every line has gone until
    the daemon's heartbeat.
    """
    steps = [arg for step in typed for arg in ("--type", *step)]
    return client.probe(
        *("terminal", address),
        *steps,
        *("--until", reached, "--timeout", str(SESSION_TIMEOUT)),
        *(("--hold",) if hold else ()),
        timeout=SESSION_TIMEOUT + 30,
    )


def wait_served(online: Online, *, old: int | None = None) -> None:
    """Wait until a LAN client gets a shell in a terminal.

    With ``old``, the daemon is a process other than that one.
    """
    router = online.router

    def is_served() -> bool:
        pid = daemon(router)
        if pid is None or pid == old:
            return False
        try:
            seen = session(online.client(), router.address, ((PROMPT, WHOAMI),), ROOT)
        except subprocess.CalledProcessError:
            return False
        return seen["session"] == "reached"

    until(
        is_served,
        timeout=SERVED_TIMEOUT,
        what="a terminal served",
        notes=lambda: [router.log(SERVICE)],
    )


@contextmanager
def following(router: Router, session: str, terminal_id: str) -> Generator[str]:
    """Follow a terminal from here as the page does, in ``session``.

    Yield the type of the web server's answer; the stream is left when
    the context exits, as a page that goes leaves it.
    """
    connection = http.client.HTTPConnection(
        router.address, HTTP_PORT, timeout=FOLLOW_TIMEOUT
    )
    try:
        connection.request(
            "GET",
            f"/ubus/subscribe/{ORBYT_TERMINAL}.{terminal_id}",
            headers={"Authorization": f"Bearer {session}"},
        )
        yield connection.getresponse().getheader("Content-Type") or ""
    finally:
        connection.close()
