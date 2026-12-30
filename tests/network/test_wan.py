"""network/wan: PPPoE, MSS clamping, prefix delegation, the flowtable.

PPPoE runs without built-in credentials.

The first two tests look at the router as it boots (its snapshot); the
rest share one router online behind the emulated ISP.
"""

import ipaddress
import re
import subprocess
from collections import Counter
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.firewall import ruleset_refused
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.isp import DELEGATED_PREFIX, POOL_SIZE, POOL_START
from orbyt_tests.sandbox.netprobe import HTTP_PORT, PORT
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    IPERF_PORTS,
    ROUTER_ADDRESS,
    WAN_DEVICE,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online

CAPABILITY = "network/wan"
# PPPoE takes 8 of Ethernet's 1500 bytes; a TCP segment's headers take
# 40 more.
PATH_MTU = 1492
MSS_MAX = PATH_MTU - 40
# IPv6's header is 20 bytes longer than IPv4's.
MSS6_MAX = PATH_MTU - 60
# Keep the download active past the flowtable offload wait and the
# subsequent server-side counter sample.
DOWNLOAD_SECONDS = 90
OFFLOAD_TIMEOUT = 60
RECEIVED_TIMEOUT = 10
# A table of the test's own: a reload of the firewall leaves it alone.
FORWARD_COUNTER = "orbyt_test_forward"


@spec(CAPABILITY, "PPPoE dial-up", "Image contains no credentials")
def test_image_has_no_credentials(router: Router, board: Board) -> None:
    assert router.run("uci get network.wan.proto") == "pppoe"
    assert router.run("uci get network.wan.device") == board.wan.device
    for option in ("username", "password"):
        assert router.returncode(f"uci -q get network.wan.{option}") != 0, option
    # The rest of the network's defaults (uci-defaults
    # 90-orbyt-defaults).
    assert router.run("uci get network.wan6.device") == "@wan"
    assert router.run("uci get network.lan.ip6assign") == "64"
    assert router.run("uci get firewall.@defaults[0].flow_offloading") == "1"


@spec(CAPABILITY, "PPPoE dial-up", "Upgrade keeps the pushed configuration")
def test_upgrade_keeps_the_pushed_configuration(
    router: Router, upgrade_image: Path
) -> None:
    # The defaults apply to a fresh configuration only; one that an
    # upgrade carries over keeps its values, however they differ
    # (uci-defaults, keep.d).
    changes = {
        "network.wan.username": "someone",
        "network.wan.password": "secret",
        "network.lan.ip6assign": "60",
        "firewall.@defaults[0].flow_offloading": "0",
        "dhcp.@dnsmasq[0].strictorder": "0",
        "qosify.wan.bandwidth_up": "30mbit",
    }
    router.run(" && ".join(f"uci set {key}={value}" for key, value in changes.items()))
    router.run("uci commit")
    router.upgrade(upgrade_image)
    assert {key: router.run(f"uci get {key}") for key in changes} == changes


@spec(CAPABILITY, "PPPoE dial-up", "Dial after pushing credentials")
def test_dial_after_pushing_credentials(online: Online) -> None:
    shown = online.router.run(f"ip -4 -o addr show dev {WAN_DEVICE}").split()
    address = shown[shown.index("inet") + 1].split("/")[0]
    offset = int(ipaddress.IPv4Address(address)) - int(
        ipaddress.IPv4Address(POOL_START)
    )
    assert 0 <= offset < POOL_SIZE
    assert address == online.wan_address


@spec(CAPABILITY, "MSS clamping", "LAN host opens a TCP connection")
def test_mss_fits_the_path(online: Online) -> None:
    client = online.client()
    # The client offers the MSS of its own link, 1460: only the router's
    # clamp brings it down to the path's. Netlink answers for the
    # namespace; its /sys would still be the host's.
    link = client.run("ip", "-o", "link", "show", "dev", "eth0").split()
    assert link[link.index("mtu") + 1] == "1500"
    for target, largest in zip(DIRECT_TARGET, (MSS_MAX, MSS6_MAX), strict=True):
        seen = client.probe("tcp", target)
        assert isinstance(seen["mss"], int), (target, seen)
        assert seen["mss"] <= largest, target
    # The path MTU itself: the largest unfragmented ping fits, one byte
    # more does not.
    payload = PATH_MTU - 28
    client.run(
        "ping", "-c", "1", "-W", "2", "-M", "do", "-s", str(payload), DIRECT_TARGET[0]
    )
    # The router answers that it would have to fragment, at the path
    # MTU.
    with pytest.raises(
        subprocess.CalledProcessError,
        match=rf"Frag needed and DF set \(mtu = {PATH_MTU}\)",
    ):
        client.run(
            "ping",
            "-c",
            "1",
            "-W",
            "2",
            "-M",
            "do",
            "-s",
            str(payload + 1),
            DIRECT_TARGET[0],
        )


@spec(CAPABILITY, "IPv6 prefix delegation", "LAN host gets IPv6")
def test_lan_host_gets_ipv6(online: Online) -> None:
    _, ipv6 = online.addresses()
    assert ipaddress.IPv6Address(ipv6) in DELEGATED_PREFIX
    # It reaches the IPv6 internet (as which address, network/nat says).
    assert online.client().probe("tcp", DIRECT_TARGET[1])["address"]


def _lan_state(online: Online, address: str) -> str:
    """Return LAN address, socket, route, and neighbor diagnostics.

    Attach when a LAN-to-LAN IPv6 connection to ``address`` fails.
    """
    server, client = online.client(), online.client("client-b")
    commands = (
        (server, ("ip", "-6", "addr", "show", "dev", "eth0")),
        (server, ("ss", "-Hltnp")),
        (client, ("ip", "-6", "route", "get", address)),
        (client, ("ip", "-6", "neigh", "show", "dev", "eth0")),
    )
    shown = []
    for namespace, command in commands:
        try:
            shown.append(
                f"{namespace.name}$ {' '.join(command)}\n{namespace.run(*command)}"
            )
        except subprocess.CalledProcessError as error:
            shown.append(f"{namespace.name}$ {' '.join(command)}: {error}")
    return "\n".join(shown)


@spec(
    CAPABILITY,
    "IPv6 inbound firewall",
    "External host connects to an internal IPv6 address",
)
def test_inbound_ipv6_is_rejected(online: Online) -> None:
    _, ipv6 = online.addresses()
    with online.client().serving():
        # The LAN reaches the server; the internet's connection is
        # refused (a reset, fw4's REJECT), not left unanswered.
        try:
            assert online.client("client-b").probe("tcp", ipv6)["address"]
        except subprocess.CalledProcessError as error:
            error.add_note(_lan_state(online, ipv6))
            raise
        refused = {"connection": "refused"}
        assert (
            online.network["inet"].probe("connect", ipv6, "--port", str(PORT))
            == refused
        )


@spec(CAPABILITY, "No ruleset, no way in", "The firewall's rules fail to load")
def test_a_ruleset_that_fails_to_load_opens_nothing(online: Online) -> None:
    router, inet = online.router, online.network["inet"]
    _, ipv6 = online.addresses()
    accepted = {"connection": "accepted"}
    with ruleset_refused(router), online.client().serving():
        # The router's web server listens on every address.
        web = ("--port", str(HTTP_PORT))
        assert online.client().probe("connect", ROUTER_ADDRESS, *web) == accepted
        assert inet.probe("connect", online.wan_address, *web) != accepted
        assert inet.probe("connect", ipv6, "--port", str(PORT)) != accepted
        assert online.client().try_probe("tcp", DIRECT_TARGET[0]) is None
    online.wait_datapath()
    assert online.client().probe("tcp", DIRECT_TARGET[0])["address"]


def _offloaded(router: Router) -> list[str]:
    """Return the download's conntrack entries with the offload flag."""
    return [
        line
        for line in router.run("cat /proc/net/nf_conntrack").splitlines()
        if f"dport={IPERF_PORTS[0]}" in line and "[OFFLOAD]" in line
    ]


def _count_forwarded(router: Router) -> None:
    """Have the router count segments to the download's server.

    The router counts them at the forward hook.

    Those are the direction the flowtable can carry. einat translates on
    pppoe-wan, so the flowtable knows a flow's replies by the LAN
    address, which they do not carry yet on the device below pppoe-wan
    where it would take them.
    """
    router.run(
        f"nft add table inet {FORWARD_COUNTER}"
        f" && nft 'add chain inet {FORWARD_COUNTER} forward"
        " { type filter hook forward priority filter; }'"
        f" && nft add rule inet {FORWARD_COUNTER} forward"
        f" tcp dport {IPERF_PORTS[0]} counter"
    )


def _forwarded(router: Router) -> int:
    """Return how many segments to the download reached forward."""
    shown = router.run(f"nft list chain inet {FORWARD_COUNTER} forward")
    counted = re.search(r"counter packets (\d+)", shown)
    assert counted is not None, shown
    return int(counted[1])


def _address(text: str) -> str:
    """Return an address as the router would read it.

    That is IPv4 for one mapped into IPv6.

    iperf3 listens on both families at once, so an IPv4 peer shows as
    ::ffff:<IPv4>.
    """
    address = ipaddress.ip_address(text)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return str(address)


def _received(inet: Netns) -> Counter[str]:
    """Return the segments the download's server received, by source.

    The key is the address they came from.

    ss shows each connection on a line of its own, its peer last, and
    below it, indented, its counters.
    """
    shown = inet.run(
        "ss", "-Htin", "state", "established", f"( sport = :{IPERF_PORTS[0]} )"
    )
    received: Counter[str] = Counter()
    peer = ""
    for line in shown.splitlines():
        if not line[:1].isspace():
            peer = _address(line.split()[-1].rsplit(":", 1)[0].strip("[]"))
        elif segments := re.search(r"\bsegs_in:(\d+)", line):
            received[peer] += int(segments[1])
    return received


def _carried(online: Online, inet: Netns) -> list[str]:
    """Return offloaded conntrack entries once flowtable offload holds.

    Require a full sample interval with zero packets hitting the forward
    hook while the server continues receiving segments from the WAN
    address. The conntrack ``[OFFLOAD]`` flag alone is insufficient
    because the kernel sets it transiently during offload attempts and
    clears it if insertion fails; untranslated packets would arrive from
    the LAN address and miss the server's socket.
    """
    forwarded = _forwarded(online.router)
    before = _received(inet)
    until(
        lambda: _received(inet)[online.wan_address] > before[online.wan_address],
        timeout=RECEIVED_TIMEOUT,
        what="segments of the download at the server",
    )
    return _offloaded(online.router) if _forwarded(online.router) == forwarded else []


@spec(
    CAPABILITY,
    "Software acceleration does not bypass NAT",
    "Check acceleration and source address while downloading",
)
def test_offloaded_flows_keep_the_wan_address(
    online: Online, record_testsuite_property: Callable[[str, object], None]
) -> None:
    inet = online.network["inet"]
    _count_forwarded(online.router)
    try:
        download = online.client().spawn(
            "iperf3",
            "--client",
            DIRECT_TARGET[0],
            "--port",
            str(IPERF_PORTS[0]),
            "--reverse",
            "--time",
            str(DOWNLOAD_SECONDS),
        )
        try:
            flow = until(
                lambda: _carried(online, inet),
                timeout=OFFLOAD_TIMEOUT,
                what="offloaded download",
            )
            record_testsuite_property("offloaded flow", flow[0])
            assert set(_received(inet)) == {online.wan_address}
        finally:
            download.terminate()
            download.wait()
    finally:
        online.router.run(f"nft delete table inet {FORWARD_COUNTER}")
