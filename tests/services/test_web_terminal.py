"""services/web-terminal: the router's shell in the web interface.

The module's router runs the terminal's daemon as the image starts it.
A LAN client holds sessions as a browser does: logged in to the web
interface, through the web server's ubus endpoint (rust-daemons D3).
Calls that a page makes go from here, in sessions the web interface's
login gives.
"""

import base64
import json
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import ORBYT_TERMINAL
from orbyt_tests.device.router import ACCESS_DENIED
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.netprobe.terminal import EVENT_STREAM, NULL_SESSION
from orbyt_tests.services import terminal

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

CAPABILITY = "services/web-terminal"
MENU = "/usr/share/luci/menu.d/luci-app-orbyt.json"
ENTRY = "admin/system/orbyt-terminal"
VIEW = "/www/luci-static/resources/view/orbyt/terminal.js"
# The emulator the page draws with, among LuCI's resources.
EMULATOR = tuple(
    f"/www/luci-static/resources/xterm/{name}"
    for name in ("xterm.js", "addon-fit.js", "xterm.css")
)
# LuCI's Simplified Chinese catalogue of Orbyt's pages, and the page's
# title in it.
CATALOGUE = "/usr/lib/lua/luci/i18n/orbyt.zh-cn.lmo"
TITLE = "终端"
# ubus's status for a call another session makes.
PERMISSION_DENIED = 6
# What the web server answers a subscription it refuses, and with what
# a stream comes.
REFUSED = -13
# The sockets the daemon listens on, one a line, as netstat names their
# owner: process id and program.
LISTENING = "netstat -ltunp 2>/dev/null"
# More output than the daemon sends past the page's acknowledgements:
# its window and one read of its past that (rust-daemons D3).
WINDOW = 256 * 1024
READ = 4 * 1024
FLOOD = "yes xxxxxxxxxxxxxxx | head -c 1048576; echo flooded-$((40 + 2))"
FLOODED = "flooded-42"
# How long a terminal no page follows lasts, and how long the daemon
# may take past that to end it and its shell.
UNFOLLOWED = 30
END_TIMEOUT = 60


@pytest.fixture(scope="module")
def served(online: Online) -> Online:
    """Await the terminal as the image starts it; return its router."""
    terminal.wait_served(online)
    return online


@pytest.fixture
def logged_in(served: Online) -> str:
    """Return a session of the web interface, logged in as root."""
    return served.router.luci_session()


@contextmanager
def _opened(router: Router, session: str) -> Generator[str]:
    """Open a terminal in ``session``; yield its id, then close it."""
    status, opened = router.ubus(session, ORBYT_TERMINAL, "open", terminal.SIZE)
    assert status == 0, (status, opened)
    terminal_id = str(opened["id"])
    try:
        yield terminal_id
    finally:
        router.ubus(session, ORBYT_TERMINAL, "close", {"id": terminal_id})


def _calls(terminal_id: str) -> dict[str, dict[str, object]]:
    """Return a call of each kind on a terminal, by its method."""
    line = base64.b64encode(f"{terminal.WHOAMI}\r".encode()).decode()
    return {
        "input": {"id": terminal_id, "data": line},
        "resize": {"id": terminal_id, "rows": 30, "cols": 100},
        "ack": {"id": terminal_id, "end": 0},
        "close": {"id": terminal_id},
    }


def _is_gone(router: Router, terminal_id: str, shells: set[int]) -> bool:
    """Return whether a terminal and its shell's processes are gone."""
    return terminal_id not in terminal.terminals(router) and not terminal.running(
        router, shells
    )


def _new_shells(router: Router, before: set[int]) -> set[int]:
    """Wait for the processes of a new terminal's shell; return them."""
    return until(
        lambda: terminal.shells(router) - before,
        timeout=terminal.SERVED_TIMEOUT,
        what="the terminal's shell started",
    )


@spec(
    CAPABILITY,
    "The shell behind the web interface's login",
    "A shell for a logged-in administrator",
)
def test_an_administrator_gets_root_s_shell(served: Online) -> None:
    seen = terminal.session(
        served.client(),
        served.router.address,
        ((terminal.PROMPT, terminal.WHOAMI),),
        terminal.ROOT,
    )
    assert seen["session"] == "reached", seen


@spec(CAPABILITY, "The shell behind the web interface's login", "Without a session")
def test_a_terminal_is_refused_without_a_session(
    served: Online, logged_in: str
) -> None:
    router = served.router
    assert router.ubus(NULL_SESSION, ORBYT_TERMINAL, "open", terminal.SIZE) == (
        ACCESS_DENIED,
        {},
    )
    with _opened(router, logged_in) as terminal_id:
        answers = {
            method: router.ubus(NULL_SESSION, ORBYT_TERMINAL, method, arguments)[0]
            for method, arguments in _calls(terminal_id).items()
        }
        assert answers == dict.fromkeys(answers, ACCESS_DENIED)
        # Followed without the session's header, and with the session
        # nobody logged in to.
        path = f"/ubus/subscribe/{ORBYT_TERMINAL}.{terminal_id}"
        for headers in ({}, {"Authorization": f"Bearer {NULL_SESSION}"}):
            status, body = router.http(path, headers=headers)
            assert (status, json.loads(body)["code"]) == (200, REFUSED), body
        assert terminal_id in terminal.terminals(router)


@spec(
    CAPABILITY,
    "The shell behind the web interface's login",
    "Another session's terminal",
)
def test_another_session_s_terminal_is_refused(served: Online, logged_in: str) -> None:
    router = served.router
    other = router.luci_session()
    assert other != logged_in
    with _opened(router, logged_in) as terminal_id:
        calls = _calls(terminal_id)
        answers = {
            method: router.ubus(other, ORBYT_TERMINAL, method, calls[method])[0]
            for method in ("input", "resize", "close")
        }
        assert answers == dict.fromkeys(answers, PERMISSION_DENIED)
        # The terminal runs on, its own session's to type into.
        assert terminal_id in terminal.terminals(router)
        assert router.ubus(logged_in, ORBYT_TERMINAL, "input", calls["input"]) == (
            0,
            {},
        )


@spec(CAPABILITY, "The shell behind the web interface's login", "No port of its own")
def test_the_daemon_listens_on_no_port(served: Online, logged_in: str) -> None:
    router = served.router
    with _opened(router, logged_in):
        pid = terminal.daemon(router)
        assert pid is not None
        sockets = router.run(LISTENING).splitlines()
        assert sockets
        assert [line for line in sockets if f" {pid}/" in line] == []


@spec(CAPABILITY, "Output paced by the page", "A page that stops drawing")
def test_a_page_that_stops_drawing_holds_the_output_back(served: Online) -> None:
    # The session acknowledges nothing once the flood is typed, until
    # the daemon's next ping: the daemon sends one after it has sent
    # nothing for its interval, so the output held is all it sent.
    seen = terminal.session(
        served.client(),
        served.router.address,
        ((terminal.PROMPT, FLOOD),),
        FLOODED,
        hold=True,
    )
    assert seen["session"] == "reached", {**seen, "printed": "..."}
    held = seen["held"]
    assert isinstance(held, int)
    assert WINDOW <= held < WINDOW + READ


@spec(CAPABILITY, "A terminal ends with its shell or its page", "The shell exits")
def test_the_page_is_told_when_the_shell_exits(served: Online) -> None:
    seen = terminal.session(
        served.client(),
        served.router.address,
        ((terminal.PROMPT, "exit 3"),),
        "never printed",
    )
    assert seen["session"] == "exited", seen
    assert seen["id"] not in terminal.terminals(served.router)


@spec(CAPABILITY, "A terminal ends with its shell or its page", "The page goes")
def test_a_terminal_ends_with_its_page(served: Online, logged_in: str) -> None:
    router = served.router
    # Closed by its page.
    before = terminal.shells(router)
    with _opened(router, logged_in) as terminal_id:
        shells = _new_shells(router, before)
        status, _ = router.ubus(logged_in, ORBYT_TERMINAL, "close", {"id": terminal_id})
        assert status == 0
        until(
            lambda: _is_gone(router, terminal_id, shells),
            timeout=END_TIMEOUT,
            what="the closed terminal gone",
        )
    # Followed, then left: it lasts for a page that comes back.
    before = terminal.shells(router)
    with _opened(router, logged_in) as terminal_id:
        shells = _new_shells(router, before)
        with terminal.following(router, logged_in, terminal_id) as answer:
            assert answer.startswith(EVENT_STREAM), answer
        assert terminal_id in terminal.terminals(router)
        until(
            lambda: _is_gone(router, terminal_id, shells),
            timeout=UNFOLLOWED + END_TIMEOUT,
            what="the terminal left gone",
        )


@spec(CAPABILITY, "The terminal restarted when it ends", "The server killed")
def test_a_killed_daemon_is_back(served: Online) -> None:
    router = served.router
    old = terminal.daemon(router)
    assert old is not None
    router.run(f"kill -9 {old}")
    terminal.wait_served(served, old=old)


@spec(CAPABILITY, "The terminal in the web interface", "The pages")
def test_the_page_is_in_the_web_interface(served: Online) -> None:
    router = served.router
    menu = json.loads(router.run(f"cat {MENU}"))
    assert menu[ENTRY]["action"] == {"type": "view", "path": "orbyt/terminal"}
    for path in (VIEW, *EMULATOR):
        assert router.returncode(f"[ -s {path} ]") == 0, path
    assert router.returncode(f"grep -q {TITLE} {CATALOGUE}") == 0
