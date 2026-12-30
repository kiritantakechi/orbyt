"""services/vpn: the tunnels behind the proxy, by backend."""

from http import HTTPStatus
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    PROXIED_TARGET,
    PROXY,
    ROUTER_ADDRESS,
)
from orbyt_tests.services.hooks import hooks
from orbyt_tests.services.proxy import (
    BACKEND,
    BIND_TIMEOUT,
    DIRECT_DOMAIN,
    EACH_BACKEND,
    NAMED_MODEL,
    proxy_start,
)
from orbyt_tests.services.vpn import WG_ADDRESSES

if TYPE_CHECKING:
    from orbyt_tests.sandbox.net import Netns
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


@spec(
    CAPABILITY,
    "Relation to the transparent proxy",
    "A direct domain named to a private address",
)
def test_a_direct_domain_leaves_private_addresses_to_the_firewall(
    proxy: Online, wireguard: WireGuard, tailnet: Tailnet, lan_host: Netns
) -> None:
    named = ("--name", f"app.{DIRECT_DOMAIN}")
    peers = {
        wireguard.peer: WG_ADDRESSES[1],
        tailnet.peer: tailnet.peer_tailscale("ip", "-4").strip(),
    }
    proxy_start(proxy.router, NAMED_MODEL)
    try:
        for device in ("wg0", "tailscale0"):
            until(
                lambda d=device: hooks(proxy.router, d) == BACKEND.lan_tunnel,
                timeout=BIND_TIMEOUT,
                what=f"the proxy on {device}",
            )
        for peer, address in peers.items():
            # The LAN and the VPNs' devices reach each other, and the
            # router serves the LAN alone.
            with peer.serving():
                seen = until(
                    lambda a=address: proxy.client("client-b").try_probe(
                        "http", a, *named
                    ),
                    timeout=BIND_TIMEOUT,
                    what=f"{peer.name}'s answer to the LAN",
                )
            assert seen["status"] == HTTPStatus.OK
            host = proxy.addresses(lan_host.name)[0]
            assert peer.probe("http", host, *named)["status"] == HTTPStatus.OK
            assert peer.try_probe("http", ROUTER_ADDRESS, *named) is None, peer.name
    finally:
        proxy_start(proxy.router)
