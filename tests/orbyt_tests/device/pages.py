"""LuCI rpcd backends invoked over ubus JSON-RPC by browser pages.

Each LuCI application queries its dedicated ubus object inside an
authenticated administrator session.
"""

from contextlib import contextmanager
from typing import TYPE_CHECKING

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject

# Per-application rpcd ubus objects.
LUCI_ORBYT = "luci.orbyt"
LUCI_TAILSCALE = "luci.tailscale"
LUCI_EINAT = "luci.einat"
LUCI_ORBYT_PROXY = "luci.orbyt-proxy"
# Direct daemon ubus object for the web terminal service.
ORBYT_TERMINAL = "orbyt.terminal"
# uhttpd enforces a 60 s script timeout and a 30 s cumulative batch
# network timeout before closing the connection; listing all init
# scripts under TCG emulation can exceed those defaults.
SERVER_LIMITS = ("script_timeout", "network_timeout")
RESTART_SERVER = "/etc/init.d/uhttpd restart"
# Maximum wait for uhttpd to accept HTTP requests after restart.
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
    ubus must take it within ``timeout``, by default what rpcd gives a
    call.
    """
    session = router.luci_session()
    status, answer = router.ubus(
        session, backend, operation, arguments, timeout=timeout
    )
    if status != 0:
        msg = f"ubus refused {backend} {operation}: {status} {answer}"
        raise AssertionError(msg)
    return answer
