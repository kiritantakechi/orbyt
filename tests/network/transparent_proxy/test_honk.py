"""network/transparent-proxy: honk's own datapath and service.

honk takes the LAN side and the WAN with eBPF programs on their tc
hooks, and the ambiguous LAN UDP with an NFQUEUE hook of its own. Its
service holds the capabilities of that datapath alone, and may pin it to
the big cores.
"""

import ipaddress
import re
import subprocess
import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.privileges import daemon, privileges
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    PROXIED_TARGET,
    PROXY,
    WAN_DEVICE,
)
from orbyt_tests.services.honk import (
    HONK,
    HONK_HOLDS_WAN,
    HONK_LAN_L2,
    HONK_NFQUEUE_TABLE,
    HONK_QUEUE,
    HONK_WAN,
)
from orbyt_tests.services.hooks import EINAT, QOSIFY, hooks, wan_holds
from orbyt_tests.services.proxy import (
    BIND_TIMEOUT,
    LAN_SIDE,
    PROXIED_DOMAIN,
    PROXY_TIMEOUT,
    proxy_model,
    proxy_pid,
    proxy_start,
    wait_proxy,
)
from orbyt_tests.services.targets import fetched, own_ipv6, udp_answer

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board
    from orbyt_tests.services.online import Online

pytestmark = HONK.alone

CAPABILITY = "network/transparent-proxy"
BRIDGE_PORTS = (
    "for root in br-lan podman0;"
    " do ls /sys/class/net/$root/brif 2>/dev/null; done; true"
)
# New UDP flows a second while the firewall reloads, and the reloads: a
# reload drops the packets waiting in honk's queue (any netfilter hook
# unregistered flushes every queue), and a verdict for one of them ended
# honk (honk #476).
NEW_FLOWS = 200
FIREWALL_RELOADS = 15
# The source ports the new flows come from in turn: each flow a new
# five-tuple for honk, while einat (10000 ports, a mapping kept for
# minutes) keeps room.
FLOW_SOURCES = 1000
# How long new flows stream in for honk to withstand them: at NEW_FLOWS
# a second the emulated router fell behind activating them one by one,
# and honk exited within minutes (honk #638).
STREAM_SECONDS = 180
# Restarts of a pinned honk: an old honk that exits before procd has
# the new instance has procd free the service, its cgroup with it, about
# one restart in eight on the emulated R4S (firmware-hygiene D4).
PINNED_RESTARTS = 20
# How soon new UDP flows go direct again once the flows that waited have
# been decided: honk drops a flow it cannot decide in time, and a client
# retries.
DRAIN_TIMEOUT = 15
# honk's programs on the cgroup2 root, by attach type: its sock_ops
# program, which acts in its own network namespace only, and its
# socket-identity capture, which records a socket's process and allows
# every operation.
CGROUP_PROGRAMS = frozenset(
    {
        ("cgroup_sock_ops", "honk_tcp_passive"),
        ("cgroup_inet_sock_create", "tproxy_wan_cg_sock_create"),
        ("cgroup_inet4_connect", "tproxy_wan_cg_connect4"),
        ("cgroup_inet6_connect", "tproxy_wan_cg_connect6"),
        ("cgroup_udp4_sendmsg", "tproxy_wan_cg_sendmsg4"),
        ("cgroup_udp6_sendmsg", "tproxy_wan_cg_sendmsg6"),
    }
)
# What honk's datapath takes, and all honk holds (service-privileges
# D2): its eBPF programs and their events, the network's administration,
# raw and low-port sockets, and the mounts and namespace of its netns.
DATAPATH_CAPABILITIES = frozenset(
    {
        "CAP_BPF",
        "CAP_PERFMON",
        "CAP_NET_ADMIN",
        "CAP_NET_RAW",
        "CAP_NET_BIND_SERVICE",
        "CAP_SYS_ADMIN",
    }
)


@spec(CAPABILITY, "Bind the LAN side and the WAN", "Check programs on each interface")
def test_honk_binds_the_lan_and_the_wan(proxy: Online, board: Board) -> None:
    router = proxy.router
    assert hooks(router, "br-lan") == HONK_LAN_L2
    wan = hooks(router, WAN_DEVICE)
    assert wan_holds(wan, EINAT, QOSIFY, HONK_WAN), wan
    # The default route's device, which honk takes for its WAN.
    assert router.run(". /lib/functions/honk.sh && honk_wan") == WAN_DEVICE
    # No device beside those: the LAN side with its bridges' ports, and
    # pppoe-wan, never the Ethernet port PPPoE runs on.
    shown = router.run("bpftool net show")
    bound = re.findall(
        r"^(\S+)\(\d+\) tcx/\w+ (lan|wan)_\w+_l[23] ", shown, re.MULTILINE
    )
    lan_side = {*LAN_SIDE, *router.run(BRIDGE_PORTS).split()}
    assert {name for name, side in bound if side == "lan"} <= lan_side, shown
    assert {name for name, side in bound if side == "wan"} == {WAN_DEVICE}, shown
    assert board.wan.device not in {name for name, _ in bound}, shown


@spec(
    CAPABILITY, "Router-originated traffic split by rule", "Check the cgroup programs"
)
def test_honk_s_cgroup_programs_leave_the_router_s_sockets_alone(proxy: Online) -> None:
    tree = proxy.router.run("bpftool cgroup tree /sys/fs/cgroup")
    attached = set(
        re.findall(r"^\d+\s+(\S+)\s+\S+\s+(\S+)\s*$", tree, flags=re.MULTILINE)
    )
    assert attached == CGROUP_PROGRAMS, tree


@spec(CAPABILITY, "Bind the LAN side and the WAN", "The WAN after a redial")
def test_honk_binds_the_new_wan_after_a_redial(proxy: Online) -> None:
    # A second flow to the target within a minute has honk pool a ready
    # connection to it through the node, from the session's address. The
    # redial takes that address away; honk drops the connection (honk
    # patch 009) rather than hand it to the next flow, which waited out
    # its timeout on it. A slow redial may outlast the pool's 30 s.
    for _ in range(2):
        assert fetched(proxy.router, PROXIED_TARGET[0])["address"] == PROXY[0]
    proxy.redial()
    # Online waits for honk's WAN programs on the new pppoe-wan beside
    # einat's and qosify's, and times the wait from the new session.
    assert proxy.recovery <= BIND_TIMEOUT
    assert fetched(proxy.router, PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "The WAN's IPv6 stays its DHCPv6 client's",
    "IPv6 on the WAN honk holds",
)
def test_the_wan_s_ipv6_stays_odhcp6c_s(proxy: Online) -> None:
    router = proxy.router
    assert router.returncode(HONK_HOLDS_WAN) == 0
    assert router.run(f"cat /proc/sys/net/ipv6/conf/{WAN_DEVICE}/accept_ra") == "0"
    # No route the kernel took from an advertisement, anywhere: netifd's
    # alone, as odhcp6c reported them, which carry the router out.
    assert router.run("ip -6 route show proto ra") == ""
    seen = ipaddress.IPv6Address(fetched(router, DIRECT_TARGET[1])["address"])
    assert seen in own_ipv6(router), seen


@spec(
    CAPABILITY,
    "Bind the LAN side and the WAN",
    "Container bridge appears after the proxy",
)
def test_container_bridge_is_bound_when_it_appears(proxy: Online) -> None:
    router = proxy.router
    pid = proxy_pid(router)
    router.run("ip link add podman0 type bridge && ip link set podman0 up")
    try:
        until(
            lambda: hooks(router, "podman0") == HONK_LAN_L2,
            timeout=BIND_TIMEOUT,
            what="honk on podman0",
        )
    finally:
        router.run("ip link del podman0")
    # The bridge going away leaves honk running, on br-lan as before.
    assert proxy_pid(router) == pid
    assert hooks(router, "br-lan") == HONK_LAN_L2


@spec(
    CAPABILITY,
    "Bind the LAN side and the WAN",
    "Container bridge appears while the proxy starts",
)
def test_container_bridge_is_bound_when_it_appears_as_honk_starts(
    proxy_restored: Online,
) -> None:
    router = proxy_restored.router
    router.run(
        "/etc/init.d/honk restart"
        " && ip link add podman0 type bridge"
        " && ip link set podman0 up"
    )
    try:
        until(
            lambda: hooks(router, "podman0") == HONK_LAN_L2,
            timeout=BIND_TIMEOUT,
            what="honk on podman0",
        )
    finally:
        router.run("ip link del podman0")


@spec(CAPABILITY, "Register a health check", "Programs missing from the WAN")
def test_health_check_fails_without_honk_on_the_wan(proxy_restored: Online) -> None:
    router = proxy_restored.router
    assert router.returncode(HONK.healthcheck) == 0
    # honk running, its LAN programs in place, one of its WAN programs
    # detached.
    shown = router.run(f"bpftool net show dev {WAN_DEVICE}")
    (link,) = re.findall(r" wan_egress_l3 prog_id \d+ link_id (\d+)", shown)
    router.run(f"bpftool link detach id {link}")
    assert proxy_pid(router)
    assert hooks(router, "br-lan") == HONK_LAN_L2
    assert router.returncode(HONK.healthcheck) != 0


@spec(
    CAPABILITY, "honk's netfilter hook outlives firewall reloads", "Reload the firewall"
)
def test_the_nfqueue_table_outlives_a_firewall_reload(proxy: Online) -> None:
    router = proxy.router
    # With its handles: a table made anew with the same rules gets other
    # ones.
    before = router.run(f"nft -a list table {HONK_NFQUEUE_TABLE}")
    router.run("fw4 -q reload")
    assert router.run(f"nft -a list table {HONK_NFQUEUE_TABLE}") == before


def _goes_direct_again(online: Online) -> None:
    """Retry a new UDP flow, as a client does, until one is answered.

    The answered flow must go direct.
    """
    address = until(
        lambda: udp_answer(online),
        timeout=DRAIN_TIMEOUT,
        what="answer to a new UDP flow",
    )
    assert address == online.wan_address


def _queued(router: Router) -> int:
    """Return how many packets honk's queue took (its id sequence)."""
    taken = router.run(
        f"awk '$1 == {HONK_QUEUE} {{ print $8 }}' /proc/net/netfilter/nfnetlink_queue"
    )
    assert taken, "honk's queue is not bound"
    return int(taken)


@spec(
    CAPABILITY,
    "honk's netfilter hook outlives firewall reloads",
    "Reload the firewall while flows wait for honk",
)
def test_honk_decides_on_through_firewall_reloads(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    proxy_start(router, proxy_model(domains=(PROXIED_DOMAIN,)))
    running = proxy_pid(router)
    queued = _queued(router)
    seconds = str(FIREWALL_RELOADS * 10)
    flows = subprocess.Popen(
        online.client().argv(
            sys.executable,
            "-m",
            "orbyt_tests.sandbox.netprobe",
            "flows",
            DIRECT_TARGET[0],
            *(
                "--rate",
                str(NEW_FLOWS),
                "--seconds",
                seconds,
                "--sources",
                str(FLOW_SOURCES),
            ),
        ),
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(FIREWALL_RELOADS):
            router.run("fw4 -q reload")
    finally:
        flows.terminate()
        flows.wait()
    assert _queued(router) > queued, "no flow waited for honk's decision"
    assert proxy_pid(router) == running
    _goes_direct_again(online)


@spec(
    CAPABILITY,
    "honk withstands a stream of new flows",
    "New UDP flows faster than honk decides them",
)
def test_honk_withstands_a_stream_of_new_flows(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    proxy_start(router, proxy_model(domains=(PROXIED_DOMAIN,)))
    running = proxy_pid(router)
    queued = _queued(router)
    online.client().probe(
        *(
            "flows",
            DIRECT_TARGET[0],
            "--rate",
            str(NEW_FLOWS),
            "--seconds",
            str(STREAM_SECONDS),
        ),
        *("--sources", str(FLOW_SOURCES)),
        timeout=STREAM_SECONDS + 60,
    )
    assert _queued(router) > queued, "no flow waited for honk's decision"
    assert proxy_pid(router) == running
    _goes_direct_again(online)


@spec(
    CAPABILITY,
    "honk's netfilter hook outlives firewall reloads",
    "Stop the proxy after a reload",
)
def test_the_nfqueue_table_goes_with_honk(proxy_restored: Online) -> None:
    router = proxy_restored.router
    router.run("fw4 -q reload")
    router.run("/etc/init.d/honk stop")
    until(lambda: not proxy_pid(router), timeout=PROXY_TIMEOUT, what="honk stopped")
    assert router.returncode(f"nft list table {HONK_NFQUEUE_TABLE}") != 0


@spec(CAPABILITY, "No other listeners", "Inspect honk's sockets")
def test_honk_listens_only_for_dns_on_loopback(proxy: Online) -> None:
    listening = proxy.router.run("ss -Hlntup | grep honk-core || true")
    local = {line.split()[4] for line in listening.splitlines()}
    assert local == {"127.0.0.1:5353"}, listening


@spec(
    CAPABILITY,
    "honk with its datapath's capabilities alone",
    "Inspect honk's privileges",
)
def test_honk_holds_its_datapath_s_capabilities_alone(proxy: Online) -> None:
    router = proxy.router
    held = privileges(router, daemon(router, "honk"))
    assert held.users == (0, 0, 0, 0)
    assert held.effective == held.permitted == DATAPATH_CAPABILITIES
    assert held.bounding == DATAPATH_CAPABILITIES
    assert held.no_new_privs


@contextmanager
def _pinning(router: Router) -> Generator[None]:
    """Have honk's CPU pinning on and committed within the context."""
    router.run("uci set honk.config.cpu_pinning=1 && uci commit honk")
    try:
        yield
    finally:
        router.run("uci set honk.config.cpu_pinning=0 && uci commit honk")


def _affinity(router: Router) -> int:
    """Return honk's CPU affinity mask."""
    return int(router.run("taskset -p $(pidof honk-core)").split()[-1], 16)


@spec(CAPABILITY, "Optional CPU pinning", "Enable CPU pinning")
def test_cpu_pinning_takes_the_big_cores(proxy_restored: Online, board: Board) -> None:
    router = proxy_restored.router
    assert router.run("uci get honk.config.cpu_pinning") == "0"
    # The big cores: the CPUs of the highest capacity the router
    # reports, which the emulator gives the board's SoC's
    # (testing/emulation). They are fewer than all, so a honk that is
    # not pinned runs elsewhere too.
    listing = router.run("grep -H . /sys/devices/system/cpu/cpu[0-9]*/cpu_capacity")
    capacities = {
        int(cpu): int(capacity)
        for cpu, capacity in re.findall(r"/cpu(\d+)/cpu_capacity:(\d+)", listing)
    }
    highest = max(capacities.values())
    cores = sorted(cpu for cpu, capacity in capacities.items() if capacity == highest)
    assert cores == list(board.big_cores)
    assert len(cores) < len(capacities)
    big = sum(1 << cpu for cpu in cores)
    running = proxy_pid(router)
    with _pinning(router):
        router.run("/etc/init.d/honk restart")
        wait_proxy(router, replacing=running)
        assert _affinity(router) == big


@spec(CAPABILITY, "Optional CPU pinning", "Disable CPU pinning")
def test_disabling_cpu_pinning_frees_honk(proxy_restored: Online, board: Board) -> None:
    router = proxy_restored.router
    cpus = router.run("ls -d /sys/devices/system/cpu/cpu[0-9]*").split()
    every = sum(1 << int(cpu.rsplit("cpu", 1)[1]) for cpu in cpus)
    running = proxy_pid(router)
    with _pinning(router):
        router.run("/etc/init.d/honk restart")
        wait_proxy(router, replacing=running)
        pinned = proxy_pid(router)
        assert _affinity(router) == sum(1 << cpu for cpu in board.big_cores)
    # A reload sets the cpuset of the running honk.
    router.run("/etc/init.d/honk reload")
    assert proxy_pid(router) == pinned
    assert _affinity(router) == every


@spec(CAPABILITY, "Optional CPU pinning", "Restart a pinned honk")
def test_every_restart_keeps_honk_pinned(proxy_restored: Online, board: Board) -> None:
    router = proxy_restored.router
    big = sum(1 << cpu for cpu in board.big_cores)
    with _pinning(router):
        affinities = []
        for _ in range(PINNED_RESTARTS):
            running = proxy_pid(router)
            router.run("/etc/init.d/honk restart")
            wait_proxy(router, replacing=running)
            affinities.append(_affinity(router))
        assert affinities == [big] * PINNED_RESTARTS, [
            f"{mask:x}" for mask in affinities
        ]
