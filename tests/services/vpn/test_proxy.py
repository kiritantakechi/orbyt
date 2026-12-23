"""services/vpn: the tunnels behind the proxy, by backend."""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services.hooks import hooks
from orbyt_tests.services.proxy import BACKEND, BIND_TIMEOUT, EACH_BACKEND

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online
    from orbyt_tests.services.vpn import Tailnet, WireGuard

pytestmark = EACH_BACKEND

CAPABILITY = "services/vpn"


@spec(
    CAPABILITY,
    "Relation to the transparent proxy",
    "WireGuard device reaches the internet",
)
def test_wireguard_is_split_by_the_proxy(proxy: Online, wireguard: WireGuard) -> None:
    until(
        lambda: hooks(proxy.router, "wg0") == BACKEND.lan_tunnel,
        timeout=BIND_TIMEOUT,
        what="the proxy on wg0",
    )
    # The targets the proxy takes and sends direct for the LAN.
    peer = wireguard.peer
    assert peer.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    assert peer.probe("tcp", DIRECT_TARGET[0])["address"] == proxy.wan_address


@spec(
    CAPABILITY,
    "Relation to the transparent proxy",
    "Tailnet device reaches a proxied target",
)
def test_tailnet_is_split_by_the_proxy(proxy: Online, tailnet: Tailnet) -> None:
    until(
        lambda: hooks(proxy.router, "tailscale0") == BACKEND.lan_tunnel,
        timeout=BIND_TIMEOUT,
        what="the proxy on tailscale0",
    )
    tailnet.use_exit_node(on=True)
    try:
        seen = until(
            lambda: tailnet.peer.try_probe("tcp", PROXIED_TARGET[0]),
            timeout=BIND_TIMEOUT,
            what="the proxied target through the exit node",
        )
        assert seen["address"] == PROXY[0]
    finally:
        tailnet.use_exit_node(on=False)
