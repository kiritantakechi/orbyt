"""services/file-sharing: the announcer beside the proxy."""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.services import smb
from orbyt_tests.services.proxy import EACH_BACKEND, proxy_restart, wait_proxy

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "services/file-sharing"


@spec(
    CAPABILITY,
    "The router announced with its shares",
    "Announced beside the proxy's DNS listener",
)
def test_the_router_is_announced_beside_the_proxy(
    sharing: Online, proxy: Online
) -> None:
    del proxy  # started second
    router, client = sharing.router, sharing.client()
    # The proxy's DNS listener takes 127.0.0.1:5353, mDNS's port, after
    # the announcer has taken its sockets, then the announcer takes them
    # again after the proxy.
    proxy_restart(router)
    router.run(f"/etc/init.d/{smb.SERVICE} restart")
    smb.wait(
        router,
        lambda: smb.apple_finds(client),
        what="the router announced by mDNS beside the proxy",
    )
    assert smb.windows_finds(client)
    wait_proxy(router)
