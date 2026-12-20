"""network/transparent-proxy: the proxy on the LAN side and the WAN.

The proxy's backend, honk or sing-box (datapath.BACKEND), splits traffic
by rule into direct and proxied, the LAN's and the router's own. It runs
with the configuration the engine renders from the test model
(orbyt_tests.services.datapath.PROXY_MODEL): the socks5 exit on the
emulated internet is its only node, PROXIED_TARGET goes through it,
everything else goes direct. The router's lifelines go direct under a
configuration that proxies everything. A test of one backend's own
datapath runs against that backend alone (``proxy_backend``).
"""

import ipaddress
import json
import re
import shlex
import signal
import subprocess
import sys
import time
import tomllib
from contextlib import contextmanager
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.privileges import daemon, privileges, user_id
from orbyt_tests.device.router import SSH_PORT
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.net import DIRECT_TARGET, PROXIED_TARGET, PROXY, WAN_DEVICE
from orbyt_tests.sandbox.netprobe import HTTP_PORT, PORT
from orbyt_tests.services import app
from orbyt_tests.services.datapath import (
    BACKEND,
    EINAT,
    GRPC_OK,
    GRPC_UNAUTHENTICATED,
    HONK,
    HONK_HOLDS_WAN,
    HONK_LAN_L2,
    HONK_NFQUEUE_TABLE,
    HONK_PROGRAMS_LEFT,
    HONK_QUEUE,
    HONK_WAN,
    NATIVE_API,
    NATIVE_API_PORT,
    NO_ANSWER,
    PROXIED,
    PROXIED_HOST,
    PROXIED_ORIGIN,
    PROXY_ENGINE,
    PROXY_MODEL,
    PROXY_MODEL_FILE,
    PROXY_TIMEOUT,
    QOSIFY,
    SING_BOX,
    SING_BOX_API,
    SING_BOX_LEFT,
    SING_BOX_TABLE,
    SING_BOX_TUN,
    as_lifeline,
    honk_start_raw,
    hooks,
    native_api,
    proxy_model,
    proxy_pid,
    proxy_rendered,
    proxy_start,
    sing_box_api,
    wait_proxy,
    wan_holds,
)
from orbyt_tests.services.vpn import WG_PORT, WireGuard

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board
    from orbyt_tests.services.datapath import Online

CAPABILITY = "network/transparent-proxy"
# The tests of one backend's own datapath (sing-box-backend D9).
HONK_ALONE = pytest.mark.proxy_backend(HONK.name)
SING_BOX_ALONE = pytest.mark.proxy_backend(SING_BOX.name)
BIND_TIMEOUT = 60
# The LAN side the proxy takes: honk binds the ports of a bridge with
# it, sing-box takes the LAN side's devices by name, and its own traffic
# by lo.
LAN_SIDE = ("br-lan", "podman0", "tailscale0", "wg0")
BRIDGE_PORTS = (
    "for root in br-lan podman0;"
    " do ls /sys/class/net/$root/brif 2>/dev/null; done; true"
)
# The proxy's model as the image installs it: a template.
TEMPLATE_DIR = "/rom/etc/orbyt-proxy"
TEMPLATE = f"{TEMPLATE_DIR}/proxy.toml"
# The requirement on the backend's configuration, and on sing-box's TUN.
CONFIGURATION = "Configuration from the proxy's model"
SING_BOX_DATAPATH = "sing-box's TUN takes the LAN side and the router's own traffic"
# The port the WireGuard interface listens on once it is changed.
MOVED_PORT = WG_PORT + 1
# The LAN connections to the router that must all be answered: one a
# second to each service at each address, for a minute (honk #456
# refused some of them).
ROUTER_CONNECTIONS = 60
# What the router's SSH server (dropbear) says first: its protocol
# version.
SSH_BANNER = "SSH-2.0-"
# A domain the rules send through the proxy: it keeps every new direct
# UDP flow's route open until honk has seen the flow's first packet,
# which waits in honk's queue meanwhile, as with any configuration that
# routes by domain.
PROXIED_DOMAIN = "example.org"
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
# and honk exited within minutes (honk 005).
STREAM_SECONDS = 180
# Restarts of a pinned honk: an old honk that exits before procd has
# the new instance has procd free the service, its cgroup with it, about
# one restart in eight on the emulated R4S (firmware-hygiene D4).
PINNED_RESTARTS = 20
# How soon new UDP flows go direct again once the flows that waited have
# been decided: honk drops a flow it cannot decide in time, and a client
# retries.
DRAIN_TIMEOUT = 15
# Connections to a target that answers each at once and closes it, and
# the seconds between two of them. After two, honk keeps a connection
# to the target ready for the next client; the target answers and
# closes that one as it is made, and honk gave it to the next client
# all the same, who read an answer made the pause before (honk 008).
ANSWERED_CONNECTIONS = 6
ANSWERED_PAUSE = 3
# How much older than its connection an answer may be: a connection
# honk made ready as the client connects is the client's to take, the
# target's close still on its way.
ANSWERED_SLACK = 1.0
# A request of the native API that needs a credential.
NATIVE_API_REQUEST = "/api/v1/dns/cache?name=example.net"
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
# What sing-box's datapath takes, and all it and its wrapper hold, as
# its own user (sing-box-backend D1): the network's administration (its
# TUN, routes, rules and table), raw and low-port sockets, and another
# process's /proc (a rule's process name).
SING_BOX_CAPABILITIES = frozenset(
    {
        "CAP_NET_ADMIN",
        "CAP_NET_RAW",
        "CAP_NET_BIND_SERVICE",
        "CAP_SYS_PTRACE",
        "CAP_DAC_READ_SEARCH",
    }
)
# The routing rules of sing-box's datapath (sing-box-backend D3): the
# one at priority 1 for its redirect routes, its marks' from 9000 on,
# the wrapper's for the router's own traffic, and sing-box's fallback.
SING_BOX_RULES = (1, 9000, 9001, 9002, 32768, 32769)
# The addresses of sing-box's TUN, where its stack listens for what the
# TUN carries.
SING_BOX_TUN_ADDRESSES = ("172.19.0.1", "[fdfe:dcba:9876::1]")


@pytest.fixture
def proxy_restored(proxy: Online) -> Iterator[Online]:
    """Restore the backend's test configuration after a test alters it.

    The model is the test model again.
    """
    yield proxy
    proxy_start(proxy.router)


@pytest.fixture
def proxy_everything(proxy_restored: Online) -> Online:
    """Run the backend with rules that proxy every target."""
    proxy_start(proxy_restored.router, proxy_model(fallback="proxy"))
    return proxy_restored


def _fetched(router: Router, address: str, command: str = "uclient-fetch") -> Any:  # noqa: ANN401 # JSON
    """Return what the target at ``address`` saw of the router's fetch.

    ``command`` fetches; the target answers with the address and port it
    saw the connection come from.
    """
    host = f"[{address}]" if ":" in address else address
    return json.loads(router.run(f"{command} -qO- http://{host}:{HTTP_PORT}/"))


def _own_ipv6(router: Router) -> set[ipaddress.IPv6Address]:
    """Return the router's global IPv6 addresses.

    netifd's routes out each name a source prefix, the WAN's or the
    delegated one, so the kernel picks a source by RFC 6724's rules
    without an outgoing interface: the WAN's address or br-lan's.
    """
    shown = router.run("ip -6 -o addr show scope global")
    return {
        ipaddress.IPv6Address(address)
        for address in re.findall(r"\binet6 ([0-9a-f:]+)/", shown)
    }


def _fetched_address(router: Router, address: str) -> str | None:
    """Return the address the target saw the router's fetch come from.

    None if the fetch failed.
    """
    try:
        return str(_fetched(router, address)["address"])
    except subprocess.CalledProcessError:
        return None


def _init(router: Router, session: str, action: str) -> None:
    """Run an action of the backend's init script as LuCI does."""
    status, reply = router.ubus(
        session, "rc", "init", {"name": BACKEND.name, "action": action}
    )
    assert status == 0, (status, reply)


@HONK_ALONE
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


@HONK_ALONE
@spec(
    CAPABILITY, "Router-originated traffic split by rule", "Check the cgroup programs"
)
def test_honk_s_cgroup_programs_leave_the_router_s_sockets_alone(proxy: Online) -> None:
    tree = proxy.router.run("bpftool cgroup tree /sys/fs/cgroup")
    attached = set(
        re.findall(r"^\d+\s+(\S+)\s+\S+\s+(\S+)\s*$", tree, flags=re.MULTILINE)
    )
    assert attached == CGROUP_PROGRAMS, tree


@spec(
    CAPABILITY,
    "Router-originated traffic split by rule",
    "Router accesses a proxied target",
)
def test_router_traffic_to_a_proxied_target_goes_through_the_node(
    proxy: Online,
) -> None:
    router = proxy.router
    for target, node in zip(PROXIED_TARGET, PROXY, strict=True):
        assert _fetched(router, target)["address"] == node, target


@spec(
    CAPABILITY,
    "Router-originated traffic split by rule",
    "Router accesses a direct target",
)
def test_router_traffic_to_a_direct_target_goes_direct(proxy: Online) -> None:
    router = proxy.router
    assert _fetched(router, DIRECT_TARGET[0])["address"] == proxy.wan_address
    seen = ipaddress.IPv6Address(_fetched(router, DIRECT_TARGET[1])["address"])
    assert seen in _own_ipv6(router), seen


@HONK_ALONE
@spec(CAPABILITY, "Bind the LAN side and the WAN", "The WAN after a redial")
def test_honk_binds_the_new_wan_after_a_redial(proxy: Online) -> None:
    # A second flow to the target within a minute has honk pool a ready
    # connection to it through the node, from the session's address. The
    # redial takes that address away; honk drops the connection (honk
    # patch 011) rather than hand it to the next flow, which waited out
    # its timeout on it. A slow redial may outlast the pool's 30 s.
    for _ in range(2):
        assert _fetched(proxy.router, PROXIED_TARGET[0])["address"] == PROXY[0]
    proxy.redial()
    # Online waits for honk's WAN programs on the new pppoe-wan beside
    # einat's and qosify's, and times the wait from the new session.
    assert proxy.recovery <= BIND_TIMEOUT
    assert _fetched(proxy.router, PROXIED_TARGET[0])["address"] == PROXY[0]


@SING_BOX_ALONE
@spec(CAPABILITY, SING_BOX_DATAPATH, "Check sing-box's datapath")
def test_sing_box_takes_the_lan_side(proxy: Online) -> None:
    router = proxy.router
    # Its TUN up, and its table.
    assert router.returncode(f"{SING_BOX.service} holds") == 0
    # Its table takes what comes in from the LAN side's devices, by
    # name, whether they exist yet or not, and from lo, the router's
    # own.
    prerouting = router.run(f"nft list chain {SING_BOX_TABLE} prerouting")
    (names,) = re.findall(r"iifname != \{ ([^}]*) \}", prerouting)
    assert {name.strip(' "') for name in names.split(",")} == {"lo", *LAN_SIDE}
    # Pre-match decides a new flow in the kernel where the rules can.
    assert (
        router.returncode(f"nft list chain {SING_BOX_TABLE} prerouting_prematch") == 0
    )
    # Its routing rules, after Tailscale's (5210 to 5270), for both
    # families.
    for family in ("-4", "-6"):
        shown = router.run(f"ip {family} rule show")
        priorities = {int(line.split(":", 1)[0]) for line in shown.splitlines()}
        assert set(SING_BOX_RULES) <= priorities, shown
    # And nothing of honk's: one backend at a time.
    assert router.returncode(HONK_PROGRAMS_LEFT) != 0


@SING_BOX_ALONE
@spec(CAPABILITY, SING_BOX_DATAPATH, "The WAN after a redial")
def test_sing_box_dials_out_of_the_new_wan(proxy: Online) -> None:
    router = proxy.router
    assert _fetched(router, PROXIED_TARGET[0])["address"] == PROXY[0]
    proxy.redial()
    # sing-box follows the default route to the new pppoe-wan.
    until(
        lambda: _fetched_address(router, PROXIED_TARGET[0]) == PROXY[0],
        timeout=BIND_TIMEOUT,
        what="the router's traffic through the node after the redial",
    )
    assert proxy.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "The router's lifelines go direct",
    "Lifelines under a configuration that proxies everything",
)
def test_the_router_s_lifelines_go_direct(proxy_everything: Online) -> None:
    online = proxy_everything
    router = online.router
    # Everything else goes through the node, the direct target too.
    assert _fetched(router, DIRECT_TARGET[0])["address"] == PROXY[0]
    # Each lifeline the backend tells by its process or its user:
    # sing-box tells the DHCP clients by their ports, which the router's
    # fetches do not come from.
    for name in BACKEND.lifelines:
        seen = _fetched(router, DIRECT_TARGET[0], as_lifeline(router, name))
        assert seen["address"] == online.wan_address, name
    # WireGuard, the kernel's, by the mark wg0 gives its packets: the
    # router dials wg-peer.
    with WireGuard.connect(online, (), router_dials=True) as tunnel:
        assert tunnel.router_endpoint() == f"{online.wan_address}:{WG_PORT}"


@spec(CAPABILITY, "The router's lifelines go direct", "A WireGuard listen port changed")
def test_a_changed_wireguard_port_goes_direct(proxy_everything: Online) -> None:
    online = proxy_everything
    # The mark goes with the interface, whatever its port: the backend
    # is not told of the change.
    online.router.uci(f"set network.wg0.listen_port='{MOVED_PORT}'", "network")
    with WireGuard.connect(online, (), router_dials=True) as tunnel:
        assert tunnel.router_endpoint() == f"{online.wan_address}:{MOVED_PORT}"


def _udp_answer(
    online: Online, target: str = DIRECT_TARGET[0], source_port: int | None = None
) -> str | None:
    """Return the address a new UDP flow to ``target`` left from.

    The flow comes from a LAN client's ``source_port``, any port without
    one. Return None without an answer.
    """
    options = () if source_port is None else ("--source-port", str(source_port))
    try:
        return str(online.client().probe("udp", target, *options)["address"])
    except subprocess.CalledProcessError:
        return None


@spec(CAPABILITY, "The router's lifelines go direct", "A LAN host on WireGuard's port")
def test_a_lan_host_on_wireguard_s_port_goes_by_the_rules(proxy: Online) -> None:
    # From WireGuard's port, a target the rules leave direct answers...
    assert _udp_answer(proxy, DIRECT_TARGET[0], WG_PORT) == proxy.wan_address
    # ...and one they proxy is not reached direct: the test's proxy
    # (socks5, TCP alone) carries no UDP, so the datagram goes
    # unanswered.
    assert _udp_answer(proxy, PROXIED_TARGET[0], WG_PORT) is None


@HONK_ALONE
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
    seen = ipaddress.IPv6Address(_fetched(router, DIRECT_TARGET[1])["address"])
    assert seen in _own_ipv6(router), seen


@HONK_ALONE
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


@HONK_ALONE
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


@spec(CAPABILITY, "Rule-based traffic splitting", "Access a direct target")
def test_direct_target_goes_direct(proxy: Online) -> None:
    assert proxy.client().probe("tcp", DIRECT_TARGET[0])["address"] == proxy.wan_address


@spec(CAPABILITY, "Rule-based traffic splitting", "Access a proxied target")
def test_proxied_target_goes_through_the_node(proxy: Online) -> None:
    assert proxy.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(CAPABILITY, "Cover both IPv4 and IPv6", "Access a proxied target over IPv6")
def test_proxied_target_over_ipv6(proxy: Online) -> None:
    assert proxy.client().probe("tcp", PROXIED_TARGET[1])["address"] == PROXY[1]


@spec(
    CAPABILITY,
    "A client never gets a connection its target has closed",
    "Connect repeatedly to a target that answers and closes",
)
def test_no_answer_is_older_than_its_connection(proxy: Online) -> None:
    client = proxy.client()
    ages = []
    for _ in range(ANSWERED_CONNECTIONS):
        time.sleep(ANSWERED_PAUSE)
        connecting = time.time_ns()
        seen = client.probe("tcp", PROXIED_TARGET[0])
        assert seen["address"] == PROXY[0]
        ages.append((connecting - cast("int", seen["answered"])) / 1e9)
    assert max(ages) < ANSWERED_SLACK, ages


@spec(
    CAPABILITY,
    "The router stays reachable from bound interfaces",
    "Connect to the router from the LAN",
)
@pytest.mark.parametrize(
    "domains", [(), (PROXIED_DOMAIN,)], ids=["by-address", "by-domain"]
)
def test_the_router_answers_the_lan(
    proxy_restored: Online, domains: tuple[str, ...]
) -> None:
    # Each second a connection to the router's web server (LuCI) and one
    # to its SSH server, at each of its LAN addresses. Routed by address
    # alone, honk's programs leave them to the kernel; with a domain
    # rule honk takes each into its own socket (TPROXY) to sniff it and
    # dials the router's service itself, the path where honk #456
    # rejected some IPv4 connections. sing-box leaves every connection
    # to an address of the router's to the kernel.
    online = proxy_restored
    proxy_start(online.router, proxy_model(domains=domains))
    client = online.client()
    addresses = online.router_addresses()
    answers = []
    for _ in range(ROUTER_CONNECTIONS):
        for address in addresses:
            url = f"http://[{address}]/" if ":" in address else f"http://{address}/"
            web = client.run(
                "curl", "-gso", "/dev/null", "-m", "5", "-w", "%{http_code}", url
            )
            ssh = client.probe("greeting", address, "--port", str(SSH_PORT))["greeting"]
            answers.append((address, web, cast("str", ssh).startswith(SSH_BANNER)))
        time.sleep(1)
    unanswered = [answer for answer in answers if answer[1:] != ("200", True)]
    assert not unanswered, unanswered


@spec(CAPABILITY, CONFIGURATION, "A changed model")
def test_a_changed_model_hot_reloads(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    pid = proxy_pid(router)
    # A direct flow runs through the reload: pings every 0.1 s, none may
    # be lost, from before the write until a second after the saved
    # configuration is in effect. nsenter runs ping in its own process:
    # the interrupt reaches ping, which then prints its summary
    # (test-fidelity D6). The interrupt can come between the last echo
    # and its reply, which ping then counts as lost without awaiting it:
    # that echo alone may go unanswered.
    pings = subprocess.Popen(
        online.client().argv("ping", "-i", "0.1", "-W", "1", DIRECT_TARGET[0]),
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    try:
        # The proxied target now goes direct as well. The engine's
        # hourly update renders the changed model and reloads the
        # backend: honk takes it in its datapath, sing-box builds its
        # own anew, while the direct flow goes on in the kernel.
        model = proxy_model(
            [address for address in PROXIED if address not in PROXIED_TARGET]
        )
        router.run(
            f"umask 077 && printf %s {shlex.quote(model)} >{PROXY_MODEL_FILE}"
            f" && {PROXY_ENGINE} update"
        )
        until(
            lambda: (
                online.client().probe("tcp", PROXIED_TARGET[0])["address"]
                == online.wan_address
            ),
            timeout=PROXY_TIMEOUT,
            what="the saved configuration in effect",
        )
        time.sleep(1)
    finally:
        pings.send_signal(signal.SIGINT)
        output, _ = pings.communicate(timeout=60)
    transmitted = re.search(r"(\d+) packets transmitted", output)
    assert transmitted, output
    replies = re.findall(r"bytes from .* icmp_seq=(\d+) ", output)
    answered = {int(seq) for seq in replies}
    assert set(range(1, int(transmitted[1]))) <= answered, output
    assert proxy_pid(router) == pid
    assert BACKEND.ready(router, pid)


@spec(CAPABILITY, CONFIGURATION, "Inspect the image")
def test_image_carries_only_a_template(proxy: Online) -> None:
    router = proxy.router
    assert BACKEND.release in router.run(BACKEND.version)
    # Its comments hold the examples, a node's share link and a
    # subscription among them: TOML reads none of them.
    template = tomllib.loads(router.run(f"cat {TEMPLATE}"))
    assert not {"subscription", "node", "api"} & template.keys(), template
    assert router.run(f"ls {TEMPLATE_DIR}").split() == ["proxy.toml"]
    # The engine renders it, with no subscription fetched, into a
    # configuration the backend's check takes as the service would run
    # it.
    rendered = proxy_rendered(router, router.run(f"cat {TEMPLATE}"))
    assert "native_api" not in rendered
    assert '"api"' not in rendered
    assert "secret" not in rendered
    # The image ships both backends disabled: no rc.d link of their own.
    links = router.run("ls /rom/etc/rc.d")
    assert HONK.name not in links
    assert SING_BOX.name not in links


@spec(CAPABILITY, CONFIGURATION, "Turn the proxy off")
def test_turning_the_proxy_off_stops_it(proxy_restored: Online) -> None:
    router = proxy_restored.router
    session = router.luci_session()
    # LuCI's Stop button, then its Start at boot switch.
    _init(router, session, "stop")
    _init(router, session, "disable")
    until(
        lambda: not proxy_pid(router) and router.returncode(BACKEND.left) != 0,
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name} stopped, its datapath gone",
    )
    assert router.returncode(f"{BACKEND.service} enabled") != 0


@spec(CAPABILITY, "Fall back to direct when stopped", "Stop the proxy")
def test_stopping_the_proxy_falls_back_to_direct(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    router.run(f"{BACKEND.service} stop")
    until(
        lambda: router.returncode(BACKEND.left) != 0,
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name}'s datapath gone",
    )
    for target in (DIRECT_TARGET[0], PROXIED_TARGET[0]):
        assert online.client().probe("tcp", target)["address"] == online.wan_address
        assert _fetched(router, target)["address"] == online.wan_address


@SING_BOX_ALONE
@spec(CAPABILITY, "Fall back to direct when stopped", "sing-box killed")
def test_a_killed_sing_box_leaves_nothing_behind(proxy_restored: Online) -> None:
    router = proxy_restored.router
    running = proxy_pid(router)
    # A crash: sing-box ends with its table, which redirects TCP to a
    # port nothing listens on then, and its routing rules in place. Its
    # wrapper removes them at once, and procd starts it again 5 s later.
    router.run(f"kill -KILL {running}")
    until(
        lambda: router.returncode(SING_BOX_LEFT) != 0,
        timeout=5,
        every=0.2,
        what="the killed sing-box's datapath gone",
    )
    wait_proxy(router, replacing=running)
    # One sing-box's rules, not two: the dead one's are gone, the one at
    # priority 1 among them, which sing-box itself never finds again.
    for family in ("-4", "-6"):
        shown = router.run(f"ip {family} rule show")
        priorities = [int(line.split(":", 1)[0]) for line in shown.splitlines()]
        assert [rule for rule in priorities if rule in SING_BOX_RULES] == list(
            SING_BOX_RULES
        ), shown


@HONK_ALONE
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


def _break_datapath(router: Router) -> None:
    """Take a part of the running backend's datapath away.

    honk loses a program on a bound interface, sing-box its table.
    """
    if BACKEND is HONK:
        shown = router.run("bpftool net show dev br-lan")
        link = re.findall(r"link_id (\d+)", shown)[0]
        router.run(f"bpftool link detach id {link}")
    else:
        router.run(f"nft delete table {SING_BOX_TABLE}")


@spec(CAPABILITY, "Register a health check", "Proxy not running")
def test_health_check_fails_without_the_proxy(proxy_restored: Online) -> None:
    router = proxy_restored.router
    assert router.returncode(BACKEND.healthcheck) == 0
    # The backend running, but a part of its datapath missing.
    _break_datapath(router)
    assert proxy_pid(router)
    assert router.returncode(BACKEND.healthcheck) != 0
    router.run(f"{BACKEND.service} stop")
    assert router.returncode(BACKEND.healthcheck) != 0


@HONK_ALONE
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
        lambda: _udp_answer(online),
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


@HONK_ALONE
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


@HONK_ALONE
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


@HONK_ALONE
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


@SING_BOX_ALONE
@spec(CAPABILITY, "sing-box leaves the firewall alone", "Restart sing-box")
def test_sing_box_leaves_the_firewall_alone(proxy: Online) -> None:
    router = proxy.router
    # A firewall reload adds fw4's rules anew, with other handles.
    before = router.run("nft -a list chain inet fw4 input")
    running = proxy_pid(router)
    router.run(f"{SING_BOX.service} restart")
    wait_proxy(router, replacing=running)
    after = router.run("nft -a list chain inet fw4 input")
    assert re.findall(r"# handle (\d+)", after) == re.findall(r"# handle (\d+)", before)
    # Nor a file of its own where fw4 includes others' rules, beside
    # OpenWrt's (sing-box's would be 0-sing-box-auto-redirect.nft).
    assert SING_BOX.name not in router.run("ls /etc/nftables.d")
    # The firmware's own rules let the TUN's traffic in.
    assert f'iifname "{SING_BOX_TUN}" accept' in after, after


@SING_BOX_ALONE
@spec(
    CAPABILITY,
    "sing-box leaves the firewall alone",
    "Reload the firewall while sing-box runs",
)
def test_sing_box_s_table_outlives_a_firewall_reload(proxy: Online) -> None:
    router = proxy.router
    # With its handles, as honk's: a table made anew gets other ones.
    # Its counters count on meanwhile, so the listing leaves them out.
    shown = f"nft --stateless -a list table {SING_BOX_TABLE}"
    before = router.run(shown)
    router.run("fw4 -q reload")
    assert router.run(shown) == before
    assert proxy.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@HONK_ALONE
@spec(CAPABILITY, "No other listeners", "Inspect honk's sockets")
def test_honk_listens_only_for_dns_on_loopback(proxy: Online) -> None:
    listening = proxy.router.run("ss -Hlntup | grep honk-core || true")
    local = {line.split()[4] for line in listening.splitlines()}
    assert local == {"127.0.0.1:5353"}, listening


@SING_BOX_ALONE
@spec(CAPABILITY, "No other listeners", "Inspect sing-box's sockets")
def test_sing_box_listens_only_for_dns_on_loopback(proxy: Online) -> None:
    router = proxy.router
    listening = router.run("ss -Hlntup | grep '\"sing-box\"' || true")
    local = {line.split()[4] for line in listening.splitlines()}
    # The ports its table redirects to, which its input chain refuses to
    # every connection it did not redirect there.
    refused = set(
        re.findall(
            r"dport (\d+) ct status ! dnat",
            router.run(f"nft list chain {SING_BOX_TABLE} input"),
        )
    )
    assert refused, "no redirect port refused"
    others = {
        address
        for address in local
        if address != "127.0.0.1:5353"
        and address.rpartition(":")[0] not in SING_BOX_TUN_ADDRESSES
        and address.rpartition(":")[2] not in refused
    }
    assert "127.0.0.1:5353" in local, listening
    assert not others, listening


@HONK_ALONE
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


@SING_BOX_ALONE
@spec(
    CAPABILITY,
    "sing-box with its datapath's capabilities alone",
    "Inspect sing-box's privileges",
)
def test_sing_box_holds_its_datapath_s_capabilities_alone(proxy: Online) -> None:
    router = proxy.router
    user = user_id(router, SING_BOX.name)
    # The jail's child, the wrapper, and its child, sing-box.
    for pid in (daemon(router, SING_BOX.name), int(proxy_pid(router))):
        held = privileges(router, pid)
        assert held.users == (user,) * 4, pid
        assert held.effective == held.permitted == SING_BOX_CAPABILITIES, pid
        assert held.bounding == held.ambient == SING_BOX_CAPABILITIES, pid
        assert held.no_new_privs, pid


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


@HONK_ALONE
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


@HONK_ALONE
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


@HONK_ALONE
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


@pytest.fixture
def native_api_on(proxy_restored: Online) -> Online:
    """Run the backend with its API in token mode, as config-push."""
    proxy_start(proxy_restored.router, PROXY_MODEL + NATIVE_API)
    return proxy_restored


@HONK_ALONE
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "Native API enabled with a token",
)
def test_the_native_api_answers_the_lan_with_its_token(native_api_on: Online) -> None:
    lan = (native_api_on.client(), native_api_on.router.address)
    status, page = native_api(*lan, "/ui/")
    assert status == HTTPStatus.OK, page
    assert page.lower().startswith("<!doctype html>"), page[:200]
    assert native_api(*lan, NATIVE_API_REQUEST)[0] == HTTPStatus.OK
    assert (
        native_api(*lan, NATIVE_API_REQUEST, token=None)[0] == HTTPStatus.UNAUTHORIZED
    )


@HONK_ALONE
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "Password login in the configuration",
)
def test_the_firmware_keeps_the_native_api_in_token_mode(
    proxy_restored: Online,
) -> None:
    router = proxy_restored.router
    # Written on the router, with no model, as LuCI's editor writes it:
    # password login, anonymous loopback and configuration writes beside
    # the token, which the model has no key for. honk refuses password
    # login beside a token, and anonymous loopback beside password
    # login: it runs, with the token alone, because the firmware's
    # settings turn all three off.
    config = proxy_rendered(router, PROXY_MODEL + NATIVE_API).replace(
        "        enabled: true\n",
        "        enabled: true\n"
        "        password_auth: true\n"
        "        allow_anonymous_loopback: true\n"
        "        config_write: true\n",
        1,
    )
    assert "password_auth" in config, config
    honk_start_raw(router, config)
    lan = (proxy_restored.client(), router.address)
    assert native_api(*lan, NATIVE_API_REQUEST)[0] == HTTPStatus.OK
    assert (
        native_api(*lan, NATIVE_API_REQUEST, token=None)[0] == HTTPStatus.UNAUTHORIZED
    )
    status, body = native_api(*lan, "/api/v1/capabilities")
    assert status == HTTPStatus.OK, body
    assert json.loads(body)["resources"]["config"]["writable"] is False


# A page of a site the model does not allow.
OTHER_ORIGIN = "https://other.example"


def _called_from_a_page(
    online: Online, path: str, origin: str, *options: str
) -> tuple[int, str]:
    """Call the backend's API as a TLS proxy forwards a page's call.

    The proxy serves the API under the model's allowed host, which it
    keeps as the Host; the page is at ``origin``. ``options`` are
    curl's. Return what ``native_api`` does.
    """
    return native_api(
        online.client(),
        online.router.address,
        path,
        options=("-H", f"Host: {PROXIED_HOST}", "-H", f"Origin: {origin}", *options),
    )


@HONK_ALONE
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "A page under an allowed host",
)
def test_the_native_api_takes_calls_from_a_page_under_an_allowed_host(
    native_api_on: Online,
) -> None:
    allowed = _called_from_a_page(native_api_on, NATIVE_API_REQUEST, PROXIED_ORIGIN)
    assert allowed[0] == HTTPStatus.OK, allowed
    other = _called_from_a_page(native_api_on, NATIVE_API_REQUEST, OTHER_ORIGIN)
    assert other[0] == HTTPStatus.FORBIDDEN, other


def _api_answers_the_lan_alone(online: Online, path: str) -> None:
    """Check that the backend's API answers ``path`` to the LAN alone.

    The WAN and the container bridge get no answer.
    """
    # The LAN gets an answer: the API listens.
    assert native_api(online.client(), online.router.address, path)[0] == HTTPStatus.OK
    # The internet reaches the router's WAN address, but not the API
    # there.
    online.network["inet"].run("ping", "-c", "1", "-W", "5", online.wan_address)
    assert native_api(online.network["inet"], online.wan_address, path)[0] == NO_ANSWER
    # The container reaches the internet through its gateway (the probe
    # server answers as it connects), but not the API on it. The
    # firmware's busybox, the container's, has an nc without -w: the
    # router bounds each try.
    container = f"timeout 20 podman exec {app.CONTAINER} nc"
    assert (
        online.router.returncode(f"{container} {DIRECT_TARGET[0]} {PORT} </dev/null")
        == 0
    )
    assert (
        online.router.returncode(
            f"{container} {app.GATEWAY} {NATIVE_API_PORT} </dev/null"
        )
        != 0
    )


@HONK_ALONE
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "Native API from outside the LAN",
)
def test_the_native_api_answers_nothing_outside_the_lan(
    native_api_on: Online, app_pod: Online
) -> None:
    del app_pod  # a container on the container bridge
    _api_answers_the_lan_alone(native_api_on, "/api")


@SING_BOX_ALONE
@spec(CAPABILITY, "sing-box's API in token mode", "API enabled with a token")
def test_sing_box_s_api_answers_the_lan_with_its_token(native_api_on: Online) -> None:
    lan = (native_api_on.client(), native_api_on.router.address)
    status, version = sing_box_api(*lan, "GetVersion")
    assert status == GRPC_OK, version
    assert SING_BOX.release.encode() in version, version
    assert sing_box_api(*lan, "GetVersion", token=None)[0] == GRPC_UNAUTHENTICATED


# The sing-box dashboard's directory, and what sing-box logs when it
# serves files it did not download (sing-box-backend D10).
DASHBOARD = "/usr/share/sing-box-dashboard"
DASHBOARD_AS_IT_IS = f"dashboard: serving user-provided files at {DASHBOARD}"


@SING_BOX_ALONE
@spec(CAPABILITY, "sing-box's API in token mode", "The dashboard from the firmware")
def test_sing_box_serves_the_firmware_s_dashboard(native_api_on: Online) -> None:
    router = native_api_on.router
    lan = (native_api_on.client(), router.address)
    # The page needs no token; the API it calls does.
    status, page = native_api(*lan, "/dashboard/", token=None)
    assert status == HTTPStatus.OK, page
    assert page.strip() == router.run(f"cat {DASHBOARD}/index.html").strip()
    log = router.run("logread")
    assert DASHBOARD_AS_IT_IS in log
    assert "updating dashboard" not in log


# A browser's question before a page's call of sing-box's API: may the
# page's origin call it with the API's token?
PREFLIGHT = (
    *("-i", "-X", "OPTIONS"),
    *("-H", "Access-Control-Request-Method: POST"),
    *("-H", "Access-Control-Request-Headers: authorization, content-type"),
)


@SING_BOX_ALONE
@spec(CAPABILITY, "sing-box's API in token mode", "A page under an allowed host")
def test_sing_box_s_api_takes_calls_from_a_page_under_an_allowed_host(
    native_api_on: Online,
) -> None:
    path = f"/{SING_BOX_API}/GetVersion"
    allowed = _called_from_a_page(native_api_on, path, PROXIED_ORIGIN, *PREFLIGHT)[1]
    assert f"access-control-allow-origin: {PROXIED_ORIGIN}" in allowed.lower(), allowed
    other = _called_from_a_page(native_api_on, path, OTHER_ORIGIN, *PREFLIGHT)[1]
    assert "access-control-allow-origin" not in other.lower(), other


@SING_BOX_ALONE
@spec(CAPABILITY, "sing-box's API in token mode", "API from outside the LAN")
def test_sing_box_s_api_answers_nothing_outside_the_lan(
    native_api_on: Online, app_pod: Online
) -> None:
    del app_pod  # a container on the container bridge
    _api_answers_the_lan_alone(native_api_on, "/dashboard/")
