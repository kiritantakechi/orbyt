"""services/vpn: WireGuard and Tailscale into the LAN.

The tests also show how each passes the proxy, and Tailscale's page.

wg-peer connects over WireGuard and routes the LAN and the proxied
target through its tunnel; ts-peer is a tailnet node that takes the LAN
through the router's subnet route and, when asked, the router as its
exit node. A LAN host reaches each of them in turn, at its address in
the tunnel or the tailnet. The proxy is on: tailnet and WireGuard
traffic alike are split by its rules. Tailscale's page is its backend's
operations, called as the page calls them: the router logged in and out
through them before the tailnet joins, its settings changed and its
connection taken down and up again after.
"""

import json
import re
import subprocess
import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_TAILSCALE, page_answer
from orbyt_tests.device.privileges import daemon, privileges
from orbyt_tests.model.image import DEFAULT_DOMAIN
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox.netprobe import PORT
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    LAN_PREFIX,
    PROXIED_TARGET,
    PROXY,
    ROUTER_ADDRESS,
)
from orbyt_tests.services.hooks import hooks
from orbyt_tests.services.proxy import BACKEND
from orbyt_tests.services.vpn import (
    HEADSCALE_URL,
    WG_ADDRESSES,
    clear,
    preauth_key,
    register,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online
    from orbyt_tests.services.vpn import Tailnet, WireGuard

CAPABILITY = "services/vpn"
MARKS_CHECK = REPO_DIR / "scripts" / "marks.sh"
MARKS = REPO_DIR / "config" / "marks.tsv"
# The router's services for the LAN alone: SSH and LuCI.
LAN_ONLY_PORTS = (22, 80)
BIND_TIMEOUT = 60
PEER_NAME = "ts-peer"
# The settings Tailscale's page shows of a node that never logged in:
# Tailscale's defaults.
DEFAULTS = frozendict(
    {"hostname": "", "routes": [], "exit_node": False, "accept_routes": False}
)
# The settings a login from the page keeps, the name the page's own.
PAGE_SETTINGS = frozendict(
    {**DEFAULTS, "hostname": "page-login", "routes": [LAN_PREFIX]}
)
# Where a login from the page writes its auth key while it runs.
LOGIN_KEYS = "/tmp/luci-tailscale-*.key"  # noqa: S108 # on the router
# A VPN's capabilities, and all tailscaled holds (service-privileges
# D2): the network's administration, raw sockets and low ports.
VPN_CAPABILITIES = frozenset({"CAP_NET_ADMIN", "CAP_NET_RAW", "CAP_NET_BIND_SERVICE"})


@pytest.fixture(scope="module")
def remote(proxy: Online, lan_host: Netns) -> Online:
    """Run the proxy, and a server on a LAN host for the peers."""
    del lan_host  # serving for the module
    return proxy


@spec(CAPABILITY, "Tailscale's state in the web interface", "A node not logged in")
def test_the_tailscale_page_says_the_node_is_not_logged_in(remote: Online) -> None:
    shown = page_answer(remote.router, LUCI_TAILSCALE, "status")
    assert (shown["running"], shown["state"], shown["logged_in"]) == (
        True,
        "NeedsLogin",
        False,
    )
    assert (shown["self"], shown["peers"], shown["login_url"]) == (None, [], None)
    assert shown["settings"] == DEFAULTS
    # The LAN, which the settings offer to advertise.
    assert shown["lan"] == LAN_PREFIX


def _logged_in(router: Router) -> JSONObject | None:
    """Return Tailscale's page once the node is logged in, connected."""
    shown = page_answer(router, LUCI_TAILSCALE, "status")
    return shown if shown["logged_in"] and shown["state"] == "Running" else None


def _is_logged_out(router: Router) -> bool:
    """Return whether the node is logged out."""
    return not page_answer(router, LUCI_TAILSCALE, "status")["logged_in"]


@spec(CAPABILITY, "Tailscale from the web interface", "Logged in and out from the page")
def test_a_node_logged_in_and_out_from_the_page(trusted_ca: Online) -> None:
    router, network = trusted_ca.router, trusted_ca.network
    clear(network)
    # tailscaled loads the trusted CAs once: after the test CA came.
    router.run("/etc/init.d/tailscale restart")
    until(
        lambda: page_answer(router, LUCI_TAILSCALE, "status")["running"],
        timeout=BIND_TIMEOUT,
        what="tailscaled",
    )
    assert page_answer(router, LUCI_TAILSCALE, "set", PAGE_SETTINGS) == {"ok": True}
    try:
        # Through a link, which the tailnet's administrator opens.
        login = {"server": HEADSCALE_URL, "key": ""}
        assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
        url = until(
            lambda: page_answer(router, LUCI_TAILSCALE, "status")["login_url"],
            timeout=BIND_TIMEOUT,
            what="the login link",
        )
        register(network, url)
        shown = until(
            lambda: _logged_in(router), timeout=BIND_TIMEOUT, what="the login"
        )
        assert shown["self"]["name"] == PAGE_SETTINGS["hostname"]
        assert shown["settings"] == PAGE_SETTINGS
        assert page_answer(router, LUCI_TAILSCALE, "login", login) == {
            "error": "logged_in"
        }
        assert page_answer(router, LUCI_TAILSCALE, "logout") == {"ok": True}
        until(lambda: _is_logged_out(router), timeout=BIND_TIMEOUT, what="the logout")
        # With an auth key, at once; the key in no file afterwards and
        # never in the log.
        key = preauth_key(network)
        login = {"server": HEADSCALE_URL, "key": key}
        assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
        until(lambda: _logged_in(router), timeout=BIND_TIMEOUT, what="the key's login")
        assert router.returncode(f"ls {LOGIN_KEYS}") != 0
        assert key not in router.run("logread")
        # What is not a control server's address is refused.
        assert page_answer(router, LUCI_TAILSCALE, "logout") == {"ok": True}
        until(lambda: _is_logged_out(router), timeout=BIND_TIMEOUT, what="the logout")
        refused = {"server": "file:///etc/passwd", "key": ""}
        assert page_answer(router, LUCI_TAILSCALE, "login", refused) == {
            "error": "login"
        }
    finally:
        if not _is_logged_out(router):
            router.run("tailscale logout")
        clear(network)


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


@contextmanager
def _serving(peer: Netns) -> Generator[None]:
    """Run a probe server on ``peer`` for the context, once it listens.

    The server answers on every address, the peer's in the tunnel or
    the tailnet among them. It binds its UDP socket after its TCP ones:
    once that is bound, both answer.
    """
    server = peer.spawn(sys.executable, "-m", "orbyt_tests.sandbox.netprobe", "serve")
    try:
        until(
            lambda: peer.run("ss", "-Hlun", f"sport = :{PORT}"),
            timeout=BIND_TIMEOUT,
            what=f"netprobe in {peer.name}",
        )
        yield
    finally:
        server.terminate()
        server.wait()


def _probe_or_none(source: Netns, kind: str, host: str) -> dict[str, object] | None:
    """Return what a ``kind`` probe from ``source`` to ``host`` saw.

    Return None without an answer.
    """
    try:
        return dict(source.probe(kind, host))
    except subprocess.CalledProcessError:
        return None


@spec(
    CAPABILITY,
    "The LAN reaches the VPNs' devices",
    "LAN host reaches a WireGuard device",
)
def test_the_lan_reaches_a_wireguard_device(
    remote: Online, wireguard: WireGuard
) -> None:
    host, address = remote.client(), WG_ADDRESSES[1]
    with _serving(wireguard.peer):
        # A connection and a datagram, each answered through the tunnel.
        assert host.probe("tcp", address)["address"]
        assert host.probe("udp", address)["from"] == address


@spec(
    CAPABILITY,
    "Relation to the transparent proxy",
    "WireGuard device reaches the internet",
)
def test_wireguard_is_split_by_the_proxy(remote: Online, wireguard: WireGuard) -> None:
    until(
        lambda: hooks(remote.router, "wg0") == BACKEND.lan_tunnel,
        timeout=BIND_TIMEOUT,
        what="the proxy on wg0",
    )
    # The targets the proxy takes and sends direct for the LAN.
    assert wireguard.peer.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    assert (
        wireguard.peer.probe("tcp", DIRECT_TARGET[0])["address"] == remote.wan_address
    )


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
    with _serving(tailnet.peer):
        # ts-peer answers through the router's subnet route, which it
        # accepts; the first packets may wait for the tunnel's path.
        seen = until(
            lambda: _probe_or_none(host, "tcp", address),
            timeout=BIND_TIMEOUT,
            what="ts-peer's TCP answer",
        )
        assert seen["address"]
        seen = until(
            lambda: _probe_or_none(host, "udp", address),
            timeout=BIND_TIMEOUT,
            what="ts-peer's UDP answer",
        )
        assert seen["from"] == address


def _online_peer(router: Router) -> JSONObject | None:
    """Return ts-peer as Tailscale's page shows it, once online."""
    peers = page_answer(router, LUCI_TAILSCALE, "status")["peers"]
    found = [peer for peer in peers if peer["name"] == PEER_NAME]
    return found[0] if found and found[0]["online"] else None


@spec(CAPABILITY, "Tailscale's state in the web interface", "A node logged in")
def test_the_tailscale_page_shows_the_node_and_its_peer(
    remote: Online, tailnet: Tailnet
) -> None:
    router = remote.router
    shown = page_answer(router, LUCI_TAILSCALE, "status")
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


@spec(
    CAPABILITY,
    "Relation to the transparent proxy",
    "Tailnet device reaches a proxied target",
)
def test_tailnet_is_split_by_the_proxy(remote: Online, tailnet: Tailnet) -> None:
    until(
        lambda: hooks(remote.router, "tailscale0") == BACKEND.lan_tunnel,
        timeout=BIND_TIMEOUT,
        what="the proxy on tailscale0",
    )
    tailnet.use_exit_node(on=True)
    try:
        seen = until(
            lambda: _probe_or_none(tailnet.peer, "tcp", PROXIED_TARGET[0]),
            timeout=BIND_TIMEOUT,
            what="the proxied target through the exit node",
        )
        assert seen["address"] == PROXY[0]
    finally:
        tailnet.use_exit_node(on=False)


@spec(CAPABILITY, "Mark bit registration", "Check the allocation table")
def test_tailscale_marks_are_registered(remote: Online, tailnet: Tailnet) -> None:
    del tailnet  # logged in: its firewall rules are in place
    rows = [
        line.split("\t") for line in MARKS.read_text(encoding="utf-8").splitlines()[1:]
    ]
    (mask,) = (int(row[0], 16) for row in rows if row[1] == "tailscale")
    subprocess.run([MARKS_CHECK], check=True, capture_output=True)
    # The marks tailscaled's own nftables rules set and match lie within
    # its mask. Its tables are the ones holding its chains, named ts-*;
    # fw4's and the proxy's tables hold their own marks.
    ruleset = remote.router.run("nft list ruleset")
    tables = re.split(r"^table ", ruleset, flags=re.MULTILINE)
    theirs = [
        table
        for table in tables
        if re.search(r"^\tchain ts-", table, flags=re.MULTILINE)
    ]
    marks = {
        int(value, 16)
        for table in theirs
        for line in table.splitlines()
        if "mark" in line
        for value in re.findall(r"(?:==|\|) (0x[0-9a-f]+)", line)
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
    before = page_answer(router, LUCI_TAILSCALE, "status")["settings"]
    changed = {**before, "hostname": "orbyt", "accept_routes": True}
    try:
        assert page_answer(router, LUCI_TAILSCALE, "set", changed) == {"ok": True}
        assert page_answer(router, LUCI_TAILSCALE, "status")["settings"] == changed
        got = json.loads(router.run("tailscale get --json"))
        assert (got["hostname"], got["accept-routes"]) == ("orbyt", True)
        # A default route (the exit node's setting advertises those)
        # and a name that is no DNS label are refused.
        for refused in (
            {**before, "routes": [LAN_PREFIX, "0.0.0.0/0"]},
            {**before, "hostname": "two words"},
        ):
            answer = page_answer(router, LUCI_TAILSCALE, "set", refused)
            assert answer == {"error": "settings"}, refused
    finally:
        page_answer(router, LUCI_TAILSCALE, "set", before)
    assert page_answer(router, LUCI_TAILSCALE, "status")["settings"] == before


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
        shown = page_answer(router, LUCI_TAILSCALE, "status")
        assert (shown["state"], shown["logged_in"]) == ("Stopped", True)
        until(
            lambda: not tailnet.is_reachable(),
            timeout=BIND_TIMEOUT,
            what="the router out of the tailnet",
        )
    finally:
        connected = page_answer(router, LUCI_TAILSCALE, "up")
    assert connected == {"ok": True}
    until(tailnet.is_reachable, timeout=BIND_TIMEOUT, what="the router in the tailnet")
    assert page_answer(router, LUCI_TAILSCALE, "status")["state"] == "Running"
