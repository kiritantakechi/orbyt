"""The backends of the image's own pages, called as the pages call them.

Each LuCI app's pages reach the router through the operations of the
app's own ubus object, in the session of the administrator logged in to
LuCI (web-pages D4, D10; luci-apps D3).
"""

from contextlib import contextmanager
from typing import TYPE_CHECKING

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject

# Each app's backend, named after its software.
LUCI_ORBYT = "luci.orbyt"
LUCI_TAILSCALE = "luci.tailscale"
LUCI_EINAT = "luci.einat"
LUCI_ORBYT_PROXY = "luci.orbyt-proxy"
# The object of a software's own daemon that a page calls itself, named
# after the object: the terminal's, each terminal's own below it by its
# id (rust-daemons D3).
ORBYT_TERMINAL = "orbyt.terminal"
# uhttpd gives a call 60 s, and a call in a batch of calls, as a page
# sends those it makes at once, what is left of 30 s after the batch's
# answer before: it closes the connection then, which the page takes for
# a request its browser aborted (general-tests D5). The emulated router
# outlasted both with the startup page's list of the init scripts, and
# the first with the check of an upgrade image.
SERVER_LIMITS = ("script_timeout", "network_timeout")
RESTART_SERVER = "/etc/init.d/uhttpd restart"
# How long the restarted web server has to answer again.
SERVER_TIMEOUT = 30.0


def _restart_server(router: Router, settings: str) -> None:
    """Apply ``settings`` to the web server, restart it, await it."""

    def answers() -> bool:
        try:
            router.http("/", timeout=5)
        except OSError:
            return False
        return True

    router.run(f"{settings} && {RESTART_SERVER}")
    until(answers, timeout=SERVER_TIMEOUT, what="the restarted web server")


@contextmanager
def longer_server_calls(router: Router, limit: int) -> Generator[None]:
    """Let a call to the router's web server take ``limit`` seconds.

    Inside the block, for both ``SERVER_LIMITS``. The settings are never
    committed, and are reverted on leaving.
    """
    settings = [f"uci set uhttpd.main.{name}={limit}" for name in SERVER_LIMITS]
    _restart_server(router, " && ".join(settings))
    try:
        yield
    finally:
        _restart_server(router, "uci revert uhttpd")


def page_answer(
    router: Router,
    backend: str,
    operation: str,
    arguments: Mapping[str, object] | None = None,
    *,
    timeout: float = 30,
) -> JSONObject:
    """Return what an app's ``backend`` answers a page's ``operation``.

    The call is made as a logged-in administrator's page makes it, and
    ubus must take it within ``timeout``; one that may take a minute
    needs ``longer_server_calls`` as well.
    """
    session = router.luci_session()
    status, answer = router.ubus(
        session, backend, operation, arguments, timeout=timeout
    )
    if status != 0:
        msg = f"ubus refused {backend} {operation}: {status} {answer}"
        raise AssertionError(msg)
    return answer
