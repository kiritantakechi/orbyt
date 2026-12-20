"""The backends of the image's own pages, called as the pages call them.

Each LuCI app's pages reach the router through the operations of the
app's own ubus object, in the session of the administrator logged in to
LuCI (web-pages D4, D10; luci-apps D3).
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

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
    ubus must take it within ``timeout``.
    """
    session = router.luci_session()
    status, answer = router.ubus(
        session, backend, operation, arguments, timeout=timeout
    )
    if status != 0:
        msg = f"ubus refused {backend} {operation}: {status} {answer}"
        raise AssertionError(msg)
    return answer
