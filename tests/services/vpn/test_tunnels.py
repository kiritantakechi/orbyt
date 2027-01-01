"""services/vpn: WireGuard and Tailscale into the LAN.

wg-peer connects over WireGuard and routes the LAN through its tunnel;
ts-peer is a tailnet node that takes the LAN through the router's subnet
route. A LAN host reaches each of them in turn, at its address in the
tunnel or the tailnet. The proxy is on, as on a router in use; how it
splits what they send, test_proxy.py has. Tailscale's page is its
backend's operations, called as the page calls them: the node's settings
changed through them, and its connection taken down and up again. The
login from the page, test_login.py has, and the relays, test_relays.py.
"""

import json
import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_TAILSCALE, page_answer
from orbyt_tests.device.privileges import daemon, privileges
from orbyt_tests.model import process
from orbyt_tests.model.image import DEFAULT_DOMAIN
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR, SCRIPTS_DIR
from orbyt_tests.sandbox.topology import LAN_PREFIX, ROUTER_ADDRESS
from orbyt_tests.services.vpn import WG_ADDRESSES, tailscale_tables

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online
    from orbyt_tests.services.vpn import Tailnet, WireGuard

CAPABILITY = "services/vpn"
MARKS = REPO_DIR / "config" / "marks.tsv"
# The marks in a rule as nft lists it: the one a mark is compared with,
# the one set in it, and the part of a mark that another is set to. The
# rest of its own mark, which a rule keeps beside what it sets, is none.
MARK_USED = re.compile(r"(?:==|\||set (?:ct|meta) mark &) (0x[0-9a-f]+)\b(?! \|)")
# The router's services for the LAN alone: SSH and LuCI.
LAN_ONLY_PORTS = (22, 80)
BIND_TIMEOUT = 60
PEER_NAME = "ts-peer"
# Exact capability set retained by tailscaled: network administration,
# raw sockets, and privileged ports.
VPN_CAPABILITIES = frozenset({"CAP_NET_ADMIN", "CAP_NET_RAW", "CAP_NET_BIND_SERVICE"})


@pytest.fixture(scope="module")
def remote(proxy: Online, lan_host: Netns) -> Online:
    """Run the proxy, and a server on a LAN host for the peers."""
    del lan_host  # serving for the module
    return proxy


@spec(CAPABILITY, "WireGuard remote access", "Remote device connects")
def test_wireguard_reaches_the_lan(remote: Online, wireguard: WireGuard) -> None:
    host = remote.addresses("client-a")[0]
    assert wireguard.peer.probe("tcp", host)["address"]
    for port in LAN_ONLY_PORTS:
        assert remote.client().probe(
            "connect", ROUTER_ADDRESS, "--port", str(port)
        ) == {"connection": "accepted"}
        assert wireguard.peer.probe("connect", ROUTER_ADDRESS, "--port", str(port)) == {
            "connection": "refused"
        }
    # The image (/rom) configures no key: the test wrote the one wg0
    # has. (OpenSSL's own configuration names a CA's key file, an
    # option of the same name.)
    assert remote.router.returncode("grep -rqs private_key /rom/etc/config") != 0


@spec(CAPABILITY, "WireGuard remote access", "Remote device resolves a LAN name")
def test_wireguard_resolves_lan_names(remote: Online, wireguard: WireGuard) -> None:
    # dnsmasq answers it at the router's end of the tunnel, by the name
    # the host gave with its lease.
    ipv4, _ = remote.addresses("client-a")
    assert wireguard.peer.probe(
        "resolve", f"client-a.{DEFAULT_DOMAIN}", "--server", WG_ADDRESSES[0]
    ) == {"rcode": 0, "answers": [ipv4]}


@spec(
    CAPABILITY,
    "The LAN reaches the VPNs' devices",
    "LAN host reaches a WireGuard device",
)
def test_the_lan_reaches_a_wireguard_device(
    remote: Online, wireguard: WireGuard
) -> None:
    host, address = remote.client(), WG_ADDRESSES[1]
    with wireguard.peer.serving():
        # A connection and a datagram, each answered through the tunnel.
        assert host.probe("tcp", address)["address"]
        assert host.probe("udp", address)["from"] == address


@spec(CAPABILITY, "Tailscale networking", "Reach the LAN via subnet route")
def test_tailnet_reaches_the_lan(remote: Online, tailnet: Tailnet) -> None:
    host = remote.addresses("client-a")[0]
    assert tailnet.peer.probe("tcp", host)["address"]
    assert "10.0.0.0/24 dev tailscale0" in tailnet.peer.run(
        "ip", "route", "show", "table", "52"
    )
    # The image (/rom) holds no tailnet state: the test logged the
    # router in.
    assert remote.router.returncode("test -e /rom/etc/tailscale/tailscaled.state") != 0


@spec(
    CAPABILITY,
    "Tailscale networking",
    "Resolve a LAN name through the subnet route",
)
def test_tailnet_resolves_lan_names(remote: Online, tailnet: Tailnet) -> None:
    # dnsmasq answers it at the router's LAN address, which the subnet
    # route reaches, by the name the host gave with its lease.
    ipv4, _ = remote.addresses("client-a")
    assert tailnet.peer.probe(
        "resolve", f"client-a.{DEFAULT_DOMAIN}", "--server", ROUTER_ADDRESS
    ) == {"rcode": 0, "answers": [ipv4]}


@spec(
    CAPABILITY, "The LAN reaches the VPNs' devices", "LAN host reaches a tailnet device"
)
def test_the_lan_reaches_a_tailnet_device(remote: Online, tailnet: Tailnet) -> None:
    host = remote.client()
    address = tailnet.peer_tailscale("ip", "-4").strip()
    with tailnet.peer.serving():
        # ts-peer answers through the router's subnet route, which it
        # accepts; the first packets may wait for the tunnel's path.
        seen = until(
            lambda: host.try_probe("tcp", address),
            timeout=BIND_TIMEOUT,
            what="ts-peer's TCP answer",
        )
        assert seen["address"]
        seen = until(
            lambda: host.try_probe("udp", address),
            timeout=BIND_TIMEOUT,
            what="ts-peer's UDP answer",
        )
        assert seen["from"] == address


def _online_peer(router: Router) -> JSONObject | None:
    """Return ts-peer as Tailscale's page shows it, once online."""
    peers = page_answer(router, LUCI_TAILSCALE, "status")["node"]["peers"]
    found = [peer for peer in peers if peer["name"] == PEER_NAME]
    return found[0] if found and found[0]["online"] else None


@spec(CAPABILITY, "Tailscale's state in the web interface", "A node logged in")
def test_the_tailscale_page_shows_the_node_and_its_peer(
    remote: Online, tailnet: Tailnet
) -> None:
    router = remote.router
    shown = page_answer(router, LUCI_TAILSCALE, "status")["node"]
    assert (shown["running"], shown["state"], shown["logged_in"]) == (
        True,
        "Running",
        True,
    )
    assert tailnet.router_address in shown["self"]["addresses"]
    settings = shown["settings"]
    assert (settings["routes"], settings["exit_node"]) == ([LAN_PREFIX], True)
    # Both approved, as headscale's administrator did.
    assert (shown["self"]["routes"], shown["self"]["exit_node"]) == ([LAN_PREFIX], True)
    peer = until(
        lambda: _online_peer(router),
        timeout=BIND_TIMEOUT,
        what=f"{PEER_NAME} online on the page",
    )
    assert peer["addresses"]
    # Reached directly at an address or through a relay.
    assert peer["address"] or peer["relay"], peer


@spec(CAPABILITY, "Mark bit registration", "Check the allocation table")
def test_tailscale_marks_are_registered(remote: Online, tailnet: Tailnet) -> None:
    del tailnet  # logged in: its firewall rules are in place
    rows = [
        line.split("\t") for line in MARKS.read_text(encoding="utf-8").splitlines()[1:]
    ]
    (mask,) = (int(row[0], 16) for row in rows if row[1] == "tailscale")
    process.run(SCRIPTS_DIR / "marks.sh")
    # The marks tailscaled's own nftables rules set and match lie within
    # its mask; fw4's and the proxy's tables hold their own marks.
    marks = {
        int(value, 16)
        for table in tailscale_tables(remote.router.run("nft list ruleset")).values()
        for line in table.splitlines()
        if "mark" in line
        for value in MARK_USED.findall(line)
    }
    assert marks
    assert all(mark & ~mask == 0 for mark in marks), [hex(mark) for mark in marks]


@spec(
    CAPABILITY,
    "tailscaled with a VPN's capabilities alone",
    "Inspect tailscaled's privileges",
)
def test_tailscaled_holds_a_vpn_s_capabilities_alone(
    remote: Online, tailnet: Tailnet
) -> None:
    del tailnet  # logged in: its device, routes and firewall rules made
    router = remote.router
    held = privileges(router, daemon(router, "tailscale"))
    assert held.users == (0, 0, 0, 0)
    assert held.effective == held.permitted == VPN_CAPABILITIES
    assert held.bounding == VPN_CAPABILITIES
    assert held.no_new_privs


@spec(CAPABILITY, "Tailscale from the web interface", "Settings from the page")
def test_the_settings_from_the_page(remote: Online, tailnet: Tailnet) -> None:
    del tailnet  # logged in, its settings the harness's
    router = remote.router

    def apply(settings: JSONObject) -> JSONObject:
        return page_answer(router, LUCI_TAILSCALE, "set", {"settings": settings})

    def shown() -> JSONObject:
        return page_answer(router, LUCI_TAILSCALE, "status")["node"]["settings"]

    before = shown()
    changes = {"hostname": "orbyt", "accept_routes": True}
    try:
        assert apply(changes) == {"ok": True}
        # What is not given stays as it is.
        assert shown() == {**before, **changes}
        got = json.loads(router.run("tailscale get --json"))
        assert (got["hostname"], got["accept-routes"]) == ("orbyt", True)
        # A default route (the exit node's setting advertises those)
        # and a name that is no DNS label are refused.
        for refused in (
            {"routes": [LAN_PREFIX, "0.0.0.0/0"]},
            {"hostname": "two words"},
        ):
            assert apply(refused) == {"error": "settings"}, refused
    finally:
        apply(before)
    assert shown() == before


@spec(
    CAPABILITY,
    "Tailscale from the web interface",
    "Disconnected and connected from the page",
)
def test_disconnected_and_connected_from_the_page(
    remote: Online, tailnet: Tailnet
) -> None:
    router = remote.router
    assert page_answer(router, LUCI_TAILSCALE, "down") == {"ok": True}
    try:
        shown = page_answer(router, LUCI_TAILSCALE, "status")["node"]
        assert (shown["state"], shown["logged_in"]) == ("Stopped", True)
        until(
            lambda: not tailnet.is_reachable(),
            timeout=BIND_TIMEOUT,
            what="the router out of the tailnet",
        )
    finally:
        connected = page_answer(router, LUCI_TAILSCALE, "up")
        until(
            tailnet.is_reachable,
            timeout=BIND_TIMEOUT,
            what="the router in the tailnet",
        )
    assert connected == {"ok": True}
    shown = page_answer(router, LUCI_TAILSCALE, "status")["node"]
    assert shown["state"] == "Running"
