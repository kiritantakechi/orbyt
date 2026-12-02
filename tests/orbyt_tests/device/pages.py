"""The backend of the image's own pages, called as the pages call it.

A page reaches the router through the operations of one ubus object,
in the session of the administrator logged in to LuCI (web-pages D4,
D10).
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from orbyt_tests.device.router import Router

BACKEND = "luci.orbyt"


def page_answer(
    router: Router, operation: str, arguments: Mapping[str, object] | None = None
) -> dict[str, Any]:
    """Return what the backend answers a page's ``operation``.

    The call is made as a logged-in administrator's page makes it, and
    ubus must take it.
    """
    session = router.luci_session()
    status, answer = router.ubus(session, BACKEND, operation, arguments)
    if status != 0:
        msg = f"ubus refused {BACKEND} {operation}: {status} {answer}"
        raise AssertionError(msg)
    return answer
