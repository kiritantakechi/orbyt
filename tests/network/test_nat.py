"""network/nat: einat's full-cone NAT44 and the masquerade fallback.

The proxy stays off in this module: every flow goes direct, so what the
internet sees is einat's work (or masquerade's) alone.
"""

import contextlib
import json
import re
import shlex
import subprocess
import sys
from typing import TYPE_CHECKING, Self

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_EINAT, page_answer
from orbyt_tests.device.paths import health_check
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.isp import RESOLVER
from orbyt_tests.sandbox.netprobe import HTTP_PORT
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    LAN_PREFIX,
    PROXIED_TARGET,
    WAN_DEVICE,
)
from orbyt_tests.services import mapping
from orbyt_tests.services.hooks import EINAT, QOSIFY, WAN, hooks, tc_programs
from orbyt_tests.services.nat import EINAT_PORTS, EINAT_TABLE, NAT_RELEASE

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online

CAPABILITY = "network/nat"
# The kernel's local ephemeral ports.
LOCAL_PORTS = range(32768, 61000)
INBOUND_MARK = "0x20000000"
# An address of the internet host no test sends to first.
NEVER_CONTACTED = RESOLVER[0]
RECOVERY = 60
HEALTHCHECK = health_check("50-einat")
# Whether einat's table is there.
HAS_TABLE = f"nft list table {EINAT_TABLE} >/dev/null 2>&1"
# Ephemeral nftables netdev table counting IPv4 packets entering an
# interface: bare IPv4 frames on the underlying Ethernet port (ignoring
# PPPoE frames) and tunnelled IPv4 packets on the PPP interface.
PACKETS_TABLE = "orbyt_test_packets"


class Listener:
    """A UDP listener on a LAN client, waiting for one datagram."""

    def __init__(self, client: Netns, port: int, timeout: float = 10) -> None:
        """Start listening and wait until the socket is bound."""
        command = ("listen", "--port", str(port), "--timeout", str(timeout))
        self.process = subprocess.Popen(
            client.argv(sys.executable, "-m", "orbyt_tests.sandbox.netprobe", *command),
            stdout=subprocess.DEVNULL,
        )
        try:
            until(
                lambda: client.run("ss", "-Hlun", f"sport = :{port}"),
                timeout=10,
                what="listener",
            )
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> Self:
        """Enter context managing the child listener process."""
        return self

    def __exit__(self, *_: object) -> None:
        """Terminate and reap the listener process if still running."""
        self.close()

    def close(self) -> None:
        """Kill and reap the listener child process if still running."""
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()

    def receives(self, send: Callable[[], object]) -> bool:
        """Return whether ``send``'s datagram arrives before timeout.

        ``send`` transmits once because the emulated datapath drops no
        datagrams.
        """
        try:
            send()
            return self.process.wait() == 0
        finally:
            self.close()


def _map(online: Online, port: int, target: str = DIRECT_TARGET[0]) -> int:
    """Send from a LAN socket on ``port`` to ``target``.

    Return the public port the send got.
    """
    seen = online.client().probe("udp", target, "--source-port", str(port))
    assert seen["address"] == online.wan_address
    assert isinstance(seen["port"], int)
    return seen["port"]


def _unasked(online: Online, port: int) -> Callable[[], object]:
    """Return what sends to the WAN's ``port`` from an unasked host.

    The sender is a host no LAN client has contacted.
    """
    return lambda: online.network["inet"].probe(
        "send", online.wan_address, "--port", str(port), "--bind", NEVER_CONTACTED
    )


def _inbound_accepted(online: Online) -> int:
    """Return the packets fw4's accept-by-mark rules counted, or -1.

    The result is -1 when fw4 has no such rules.
    """
    ruleset = online.router.run("nft list chain inet fw4 forward_wan")
    rule = rf"meta mark & {INBOUND_MARK} == {INBOUND_MARK} counter packets (\d+)"
    counts = [int(count) for count in re.findall(rule, ruleset)]
    return sum(counts) if counts else -1


def _is_masqueraded(online: Online, port: int) -> bool:
    """Return whether the firewall translates the LAN's TCP and UDP.

    Masquerade keeps a free source port, as ``port`` is; einat gives one
    of its own.
    """
    udp = online.client().probe("udp", DIRECT_TARGET[0], "--source-port", str(port))
    tcp = online.client().probe("tcp", DIRECT_TARGET[0])
    assert {udp["address"], tcp["address"]} == {online.wan_address}
    return udp["port"] == port and tcp["port"] not in EINAT_PORTS


def _einat_attached(online: Online) -> None:
    until(
        lambda: hooks(online.router, WAN_DEVICE) == WAN,
        timeout=RECOVERY,
        what=f"einat on {WAN_DEVICE}, before qosify",
        notes=lambda: [
            f"{WAN_DEVICE} holds {hooks(online.router, WAN_DEVICE)}",
            online.router.run("logread -e einat -e procd | tail -n 20"),
        ],
    )


@pytest.fixture
def einat_restored(online: Online) -> Iterator[Online]:
    """Restore einat after a test stops, detaches or reconfigures it.

    The next test finds its programs attached and its firewall rule in.
    """
    yield online
    online.router.run("/etc/init.d/einat restart")
    online.wait_datapath()


@spec(CAPABILITY, "The NAT in the web interface", "The NAT's page")
def test_the_nat_page_shows_einat_on_the_wan(online: Online) -> None:
    _einat_attached(online)
    shown = page_answer(online.router, LUCI_EINAT, "status")
    assert (shown["enabled"], shown["running"]) == (True, True)
    assert (shown["ifname"], shown["device"]) == (WAN_DEVICE, True)
    assert (shown["ingress"], shown["egress"]) == (True, True)
    assert [address.split("/")[0] for address in shown["addresses"]] == [
        online.wan_address
    ]
    assert shown["ports"] == f"{EINAT_PORTS.start}-{EINAT_PORTS.stop - 1}"
    assert shown["mark"] == INBOUND_MARK


@spec(CAPABILITY, "Full-cone NAT44", "Endpoint-independent mapping")
def test_mapping_is_endpoint_independent(online: Online) -> None:
    first, second = _map(online, 41000), _map(online, 41000, PROXIED_TARGET[0])
    assert first == second
    assert first in EINAT_PORTS


@spec(CAPABILITY, "Full-cone NAT44", "Endpoint-independent filtering")
def test_filtering_is_endpoint_independent(online: Online) -> None:
    public = _map(online, 41001)
    assert Listener(online.client(), 41001).receives(_unasked(online, public))


@contextlib.contextmanager
def _packets_at(router: Router, device: str) -> Generator[Callable[[], int]]:
    """Count the IPv4 packets that enter ``device``; yield the count.

    The count runs while the context lasts. By their protocol, which a
    PPP device's packets carry without a link-layer header as an
    Ethernet device's carry with one.
    """
    hook = f"{{ type filter hook ingress device {device} priority -500; }}"
    router.run(
        f"nft add table netdev {PACKETS_TABLE}"
        f" && nft add chain netdev {PACKETS_TABLE} ingress {shlex.quote(hook)}"
        f" && nft add rule netdev {PACKETS_TABLE} ingress meta protocol ip counter"
    )

    def counted() -> int:
        listed = json.loads(router.run(f"nft -j list table netdev {PACKETS_TABLE}"))
        return int(
            sum(
                expression["counter"]["packets"]
                for entry in listed["nftables"]
                for expression in entry.get("rule", {}).get("expr", [])
                if "counter" in expression
            )
        )

    try:
        yield counted
    finally:
        router.run(f"nft delete table netdev {PACKETS_TABLE}")


@spec(
    CAPABILITY,
    "Accept only einat-translated inbound connections",
    "Inbound packet with spoofed destination",
)
def test_spoofed_inbound_is_dropped(online: Online, board: Board) -> None:
    # Structurally: einat's mark is the only way from wan into lan for a
    # new flow (OpenWrt's default accepts of ESP and ISAKMP are gone).
    accepts = [
        line
        for line in online.router.run(
            "nft list chain inet fw4 forward_wan"
        ).splitlines()
        if "accept" in line and "icmpv6" not in line
    ]
    assert accepts, "no accept rule at all"
    assert all(
        f"meta mark & {INBOUND_MARK} == {INBOUND_MARK}" in line for line in accepts
    ), accepts
    ipv4, _ = online.addresses()
    isp = online.network["isp"]
    wan = board.wan.device
    mac = online.router.run(f"cat /sys/class/net/{wan}/address")
    # Through the PPP session, routed by the ISP to an internal
    # address...
    isp.run("ip", "route", "replace", LAN_PREFIX, "dev", online.session.interface)
    try:
        with (
            Listener(online.client(), 41002) as listener,
            _packets_at(online.router, WAN_DEVICE) as packets,
        ):
            assert not listener.receives(
                lambda: isp.probe("send", ipv4, "--port", "41002")
            )
            assert packets() > 0, f"no packet reached {WAN_DEVICE}"
    finally:
        isp.run("ip", "route", "del", LAN_PREFIX)
    # ...and as a bare frame on the Ethernet segment under PPPoE,
    # which the WAN port takes.
    with (
        Listener(online.client(), 41003) as listener,
        _packets_at(online.router, wan) as frames,
    ):
        assert not listener.receives(
            lambda: isp.probe(
                "inject",
                "eth0",
                "--mac",
                mac,
                "--source",
                NEVER_CONTACTED,
                "--destination",
                ipv4,
                "--port",
                "41003",
            )
        )
        assert frames() > 0, f"no frame reached {wan}"


@spec(
    CAPABILITY,
    "Accept only einat-translated inbound connections",
    "Inbound packet to a mapped port",
)
def test_inbound_to_a_mapped_port_is_accepted(
    online: Online, einat_restored: Online
) -> None:
    del einat_restored
    # The einat our mark patch applies to: it prints its version first,
    # "version: <version> features: ...".
    assert online.router.run("einat --version").split()[:2] == ["version:", NAT_RELEASE]
    before = _inbound_accepted(online)
    public = _map(online, 41004)
    assert Listener(online.client(), 41004).receives(_unasked(online, public))
    # Inbound packets enter only when marked by einat: without
    # --inbound-mark, einat leaves them unmarked and fw4 drops them.
    assert _inbound_accepted(online) > before >= 0
    online.router.run(
        "uci set einat.config.inbound_mark=0 && /etc/init.d/einat restart"
    )
    try:
        _einat_attached(online)
        until(
            lambda: _inbound_accepted(online) == -1,
            timeout=RECOVERY,
            what="no mark rule",
        )
        public = _map(online, 41005)
        listener = Listener(online.client(), 41005, timeout=5)
        assert not listener.receives(_unasked(online, public))
    finally:
        online.router.run("uci revert einat")


@spec(
    CAPABILITY,
    "Accept only einat-translated inbound connections",
    "Inbound packet to a port a host asked for",
)
def test_inbound_to_a_port_a_host_asked_for_is_accepted(online: Online) -> None:
    router, host = online.router, online.client()
    mapping.enable(router)
    try:
        # A datagram to a port nobody mapped stays out.
        assert not Listener(host, 41010, timeout=5).receives(_unasked(online, 40010))
        given = mapping.ask(
            host,
            *("natpmp-map", router.address, "--protocol", "udp"),
            *("--internal", "41010", "--external", "40010"),
        )
        assert (given["result"], given["external"]) == (0, 40010), given
        assert Listener(host, 41010).receives(_unasked(online, 40010))
        # And the mapping lets in no other port with it.
        assert not Listener(host, 41011, timeout=5).receives(_unasked(online, 40011))
    finally:
        mapping.disable(router)


@spec(CAPABILITY, "Other protocols still use masquerade", "IPsec ESP traffic")
def test_esp_is_masqueraded(online: Online) -> None:
    assert online.client().probe("esp", DIRECT_TARGET[0]) == {
        "address": online.wan_address
    }


@spec(CAPABILITY, "Fall back to masquerade when einat stops", "Stop einat")
def test_stopping_einat_falls_back_to_masquerade(
    online: Online, einat_restored: Online
) -> None:
    del einat_restored
    online.router.run("/etc/init.d/einat stop")
    # procd only signals einat: its programs and its table go with it as
    # it exits, which can be a moment after the init script returns.
    # qosify's programs stay.
    until(
        lambda: (
            hooks(online.router, WAN_DEVICE) == QOSIFY
            and online.router.returncode(HAS_TABLE) != 0
        ),
        timeout=RECOVERY,
        what="einat's programs and table gone",
    )
    assert _is_masqueraded(online, 41006)
    # The accept-by-mark rule goes with a reload of fw4 a moment later,
    # and nothing unasked comes in.
    until(
        lambda: _inbound_accepted(online) == -1,
        timeout=RECOVERY,
        what="no mark rule",
    )
    listener = Listener(online.client(), 41006, timeout=5)
    assert not listener.receives(_unasked(online, 41006))


@spec(CAPABILITY, "Fall back to masquerade when einat stops", "einat killed")
def test_a_killed_einat_falls_back_to_masquerade(online: Online) -> None:
    router = online.router
    _einat_attached(online)
    assert router.returncode(HAS_TABLE) == 0
    # The table is gone before procd, which waits 5 s, starts einat
    # again and it has its table anew.
    router.run(
        "kill -KILL $(pidof einat) && tries=0"
        f" && while {HAS_TABLE}; do"
        ' [ "$tries" -lt 4 ] || exit 1; tries=$((tries + 1)); sleep 1; done'
    )
    until(
        lambda: router.returncode(HAS_TABLE) == 0,
        timeout=RECOVERY,
        what="einat started again",
    )
    _einat_attached(online)
    assert _map(online, 41008) in EINAT_PORTS


@spec(CAPABILITY, "Fall back to masquerade when einat stops", "Another WAN interface")
def test_einat_leaves_another_wan_to_masquerade(
    online: Online, einat_restored: Online
) -> None:
    del einat_restored
    router = online.router
    # einat waits for a device of another name than the WAN's.
    router.run("uci set einat.config.ifname=wan9 && /etc/init.d/einat restart")
    try:
        until(
            lambda: (
                hooks(router, WAN_DEVICE) == QOSIFY
                and router.returncode(f"{HAS_TABLE} && pidof einat >/dev/null") == 0
            ),
            timeout=RECOVERY,
            what="einat started for the other device",
        )
        assert _is_masqueraded(online, 41009)
    finally:
        router.run("uci revert einat")


@spec(
    CAPABILITY,
    "Fall back to masquerade when einat stops",
    "The firewall stopped and started",
)
def test_the_firewall_s_restart_leaves_einat_its_traffic(online: Online) -> None:
    router = online.router
    _einat_attached(online)
    router.run("/etc/init.d/firewall stop && /etc/init.d/firewall start")
    assert router.returncode(HAS_TABLE) == 0
    assert _map(online, 41012) in EINAT_PORTS


@spec(
    CAPABILITY,
    "Port range isolated from local ports",
    "Local connections not rewritten",
)
def test_local_connections_keep_their_port(online: Online) -> None:
    body = online.router.run(
        f"uclient-fetch -qO- http://{DIRECT_TARGET[0]}:{HTTP_PORT}/"
    )
    seen = json.loads(body)
    assert seen["address"] == online.wan_address
    assert seen["port"] in LOCAL_PORTS
    # The router's own conntrack entry has the same port: nothing
    # rewrote it.
    conntrack = online.router.run("cat /proc/net/nf_conntrack")
    assert f"dst={DIRECT_TARGET[0]} sport={seen['port']} dport={HTTP_PORT}" in conntrack
    # einat's external port range stays disjoint from and below the
    # kernel's local ephemeral port range.
    assert online.router.run("uci get einat.config.ports") == "20000-29999"
    assert (
        int(online.router.run("cut -f1 /proc/sys/net/ipv4/ip_local_port_range"))
        > EINAT_PORTS.stop
    )


@spec(CAPABILITY, "No IPv6 translation", "LAN reaches external hosts over IPv6")
def test_ipv6_is_not_translated(online: Online) -> None:
    _, ipv6 = online.addresses()
    assert online.client().probe("tcp", DIRECT_TARGET[1])["address"] == ipv6


@spec(CAPABILITY, "Automatic recovery after redial", "Redial after PPPoE disconnect")
def test_full_cone_after_redial(online: Online) -> None:
    previous = online.redial()
    assert online.wan_address != previous.peer
    assert online.recovery <= RECOVERY
    first, second = _map(online, 41007), _map(online, 41007, PROXIED_TARGET[0])
    assert first == second
    listener = Listener(online.client(), 41007)
    assert listener.receives(_unasked(online, first)), online.router.run(
        "nft list chain inet fw4 forward_wan; logread -e einat | tail -n 10"
    )


@spec(CAPABILITY, "Register a health check", "einat turned off")
def test_the_health_check_asks_nothing_of_an_einat_turned_off(
    online: Online, einat_restored: Online
) -> None:
    del einat_restored
    router = online.router
    router.run("/etc/init.d/einat stop && /etc/init.d/einat disable")
    try:
        assert router.returncode(HEALTHCHECK) == 0
    finally:
        router.run("/etc/init.d/einat enable")
    router.run("uci set einat.config.enabled=0")
    try:
        assert router.returncode(HEALTHCHECK) == 0
    finally:
        router.run("uci revert einat")


@spec(CAPABILITY, "Register a health check", "PPPoE not yet connected")
def test_the_health_check_follows_einat(online: Online, einat_restored: Online) -> None:
    del einat_restored
    router = online.router
    assert router.returncode(HEALTHCHECK) == 0
    # No pppoe-wan yet: einat waits for it, and the check passes.
    router.run("ifdown wan")
    try:
        until(
            lambda: router.returncode(f"[ -e /sys/class/net/{WAN_DEVICE} ]") != 0,
            timeout=30,
            what=f"{WAN_DEVICE} gone",
        )
        assert router.returncode("pidof einat >/dev/null") == 0
        assert router.returncode(HEALTHCHECK) == 0
    finally:
        router.run("ifup wan")
        online.reconnected()
    # An einat that does not run fails the check.
    router.run("/etc/init.d/einat stop")
    until(
        lambda: router.returncode("pidof einat >/dev/null") != 0,
        timeout=30,
        what="einat gone",
    )
    assert router.returncode(HEALTHCHECK) != 0
    router.run("/etc/init.d/einat start")
    until(
        lambda: router.returncode(HEALTHCHECK) == 0,
        timeout=RECOVERY,
        what="einat attached",
    )
    # Nor is an einat enough whose table is gone, or that is not
    # attached to pppoe-wan.
    router.run(f"nft delete table {EINAT_TABLE}")
    assert router.returncode(HEALTHCHECK) != 0
    router.run("/etc/init.d/einat restart")
    until(
        lambda: router.returncode(HEALTHCHECK) == 0,
        timeout=RECOVERY,
        what="einat's table",
    )
    # einat's links alone: qosify's are on the same hooks.
    einat = {name for names in EINAT.values() for name in names}
    for program in tc_programs(router, WAN_DEVICE):
        if program["name"] in einat:
            router.run(f"bpftool link detach id {program['link_id']}")
    assert router.returncode(HEALTHCHECK) != 0
