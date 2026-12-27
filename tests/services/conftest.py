"""Fixtures for operator-configured router services.

Services without factory defaults — SMB user accounts, WireGuard peers,
and Tailscale enrollment — are configured the way ``config-push`` or an
administrator sets them up. Because each module's router resets to its
post-boot snapshot on teardown, only external sandbox state
(``wg-peer``, ``ts-peer``, ``headscale``, and the LAN probe server)
requires explicit cleanup here.
"""

import sys
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.netprobe import PORT
from orbyt_tests.sandbox.topology import DIRECT_TARGET, LAN_PREFIX, PROXIED_TARGET
from orbyt_tests.services import app
from orbyt_tests.services.vpn import Tailnet, WireGuard

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.sandbox.net import Netns, Network
    from orbyt_tests.services.online import Online


@pytest.fixture(scope="module")
def lan_host(network: Network) -> Iterator[Netns]:
    """Run a probe server on ``client-a`` and yield its namespace."""
    client = network["client-a"]
    server = client.spawn(sys.executable, "-m", "orbyt_tests.sandbox.netprobe", "serve")
    try:
        until(
            lambda: client.run("ss", "-Hltn", f"sport = :{PORT}"),
            timeout=10,
            what="the LAN host's server",
        )
        yield client
    finally:
        server.terminate()
        server.wait()


@pytest.fixture(scope="module")
def wireguard(online: Online) -> Iterator[WireGuard]:
    """Connect ``wg-peer`` and route LAN, Pod, and target subnets."""
    routes = (
        LAN_PREFIX,
        f"{app.ADDRESS}/32",
        f"{PROXIED_TARGET[0]}/32",
        f"{DIRECT_TARGET[0]}/32",
    )
    with WireGuard.connect(online, routes) as tunnel:
        yield tunnel


@pytest.fixture(scope="module")
def tailnet(trusted_ca: Online) -> Iterator[Tailnet]:
    """Log the router and ts-peer into headscale."""
    with Tailnet.join(trusted_ca) as joined:
        yield joined
