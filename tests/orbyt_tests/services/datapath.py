"""The router online behind the emulated ISP, and its datapath's state.

``Online`` is the router with its dial-up credentials pushed: its PPP
session at the ISP, its WAN address, the LAN clients with their
addresses, and a redial. The rest reads the datapath's state on the
router: which programs sit on which tc hook of a device (``hooks``,
``wan_holds``), the proxy's backend the tests run against (``BACKEND``),
and the proxy's model, from which the backend's configuration is
rendered, in the tests.
"""

import base64
import ipaddress
import json
import os
import re
import shlex
import subprocess
import time
from collections import defaultdict
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Self, cast

from orbyt_tests.device.arguments import command_lines
from orbyt_tests.device.paths import health_check, scratch
from orbyt_tests.device.router import REACHABLE_TIMEOUT
from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import feed_variable
from orbyt_tests.sandbox.internet import CLOUDFLARE_EDGE, RELEASES, SERVERS
from orbyt_tests.sandbox.isp import DELEGATED_PREFIX, LOGIN, RESOLVER, WAN_PREFIX
from orbyt_tests.sandbox.net import (
    DIRECT_NAME,
    DIRECT_TARGET,
    DNS_PORT,
    PROXIED_TARGET,
    PROXY,
    PROXY_PORT,
    WAN_DEVICE,
)
from orbyt_tests.sandbox.netprobe import HTTP_PORT

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.isp import ISP, Session
    from orbyt_tests.sandbox.net import Netns, Network

ONLINE_TIMEOUT = 180
PROXY_TIMEOUT = 120
# The programs of each component, as bpftool names them.
EINAT = frozendict({"tcx/ingress": ["ingress_rev_snat"], "tcx/egress": ["egress_snat"]})
QOSIFY = frozendict(
    {"tcx/ingress": ["qosify_classify"], "tcx/egress": ["qosify_classify"]}
)
# qosify without tcx (its option tcx set to 0): cls_bpf filters under
# clsact, which bpftool shows by the filters' names.
QOSIFY_CLSACT = frozendict(
    {
        "clsact/ingress": ["qosify_ingress_ip"],
        "clsact/egress": ["qosify_egress_ip"],
    }
)
# pppoe-wan's programs in run order while the proxy is off: einat's
# first, then qosify's.
WAN = frozendict({hook: [*EINAT[hook], *QOSIFY[hook]] for hook in EINAT})
# einat's public ports (its UCI default).
EINAT_PORTS = range(20000, 30000)
# honk's LAN programs on a bridge (br-lan, podman0), and on a device
# without Ethernet headers (tailscale0, wg0).
HONK_LAN_L2 = frozendict(
    {"tcx/ingress": ["lan_ingress_l2"], "tcx/egress": ["lan_egress_l2"]}
)
HONK_LAN_L3 = frozendict(
    {"tcx/ingress": ["lan_ingress_l3"], "tcx/egress": ["lan_egress_l3"]}
)
# honk's WAN programs on pppoe-wan, the default route's device, which
# has no Ethernet headers (honk-router-traffic D1).
HONK_WAN = frozendict(
    {"tcx/ingress": ["wan_ingress_l3"], "tcx/egress": ["wan_egress_l3"]}
)
# Whether honk's WAN programs sit on the device of the router's default
# route, if there is one: honk's own test, which its health check runs.
HONK_HOLDS_WAN = (
    ". /lib/functions/honk.sh && wan=$(honk_wan)"
    ' && { [ -z "$wan" ] || honk_holds "$wan" wan; }'
)
# Whether any of honk's programs is left on a device.
HONK_PROGRAMS_LEFT = (
    "bpftool net show"
    " | grep -q -E ' tcx/(ingress|egress) (lan|wan)_(ingress|egress)_l[23] '"
)
# honk's own nftables table: the NFQUEUE hook of ambiguous LAN UDP.
HONK_NFQUEUE_TABLE = "inet honk_nfqueue"
# sing-box's TUN and its nftables table (sing-box-backend D3).
SING_BOX_TUN = "sing-box0"
SING_BOX_TABLE = "inet sing-box"
# The routing rule that sends the packets sing-box marks into its TUN.
SING_BOX_RULE = 9001
# Whether any of sing-box's datapath is left: its TUN, its table, or its
# routing rule.
SING_BOX_LEFT = (
    f"{{ ip link show dev {SING_BOX_TUN} || nft list table {SING_BOX_TABLE}"
    f' || [ -n "$(ip rule show pref {SING_BOX_RULE})" ]; }} >/dev/null 2>&1'
)
# The router's lifelines, which the proxy sends direct whatever the
# configuration says (honk-router-traffic D2), by the names of their
# processes, and the users of their own those that have one run as.
LIFELINES = ("udhcpc", "odhcp6c", "ntpd", "dnsmasq", "tailscaled", "cloudflared")
LIFELINE_USERS = frozendict(
    {"ntpd": "ntp", "dnsmasq": "dnsmasq", "cloudflared": "cloudflared"}
)
# The fw4 rules einat's instance brings (feed/net/einat/files/init): its
# nat rule (no masquerade) and its rule (accept what it translated
# back). They come with a firewall reload, after its programs are
# attached; fw4 names them after the instance, "ubus:einat[instance1]
# nat 0".
EINAT_RULE = re.compile(r"ubus:einat\[\w+\] (nat|rule) \d+")
LAN_CLIENTS = ("client-a", "client-b")
# What a failure's report shows of the datapath (failure-diagnostics
# D3): each LAN client's addresses and routes, the router's WAN and its
# log with the firewall's reloads, the kernel's storage messages (a full
# or failing overlay shows there), the backend's log (Backend.log), the
# ISP's log.
CLIENT_STATE = (
    ("ip", "addr", "show", "dev", "eth0"),
    ("ip", "-4", "route"),
    ("ip", "-6", "route"),
)
ROUTER_STATE = (
    "ifstatus wan",
    "ifstatus wan6",
    "logread | grep -e pppd -e odhcp6c -e odhcpd -e netifd -e firewall | tail -n 60",
    "dmesg | grep -iE 'f2fs|mmc|I/O error|no space' | tail -n 20",
)
ISP_LOG_LINES = 40
# What a wait for the datapath on pppoe-wan reports when it times out:
# which device qosify took for each of its interfaces and whether it set
# it up, the device as it is now, what tc holds on it, and the end of
# the log. tailscaled logs every route change, and the emulated ISP
# advertises its prefixes every few seconds.
WAN_STATE = (
    f"{{ ubus call qosify status; ip -o link show dev {WAN_DEVICE};"
    f" tc qdisc show dev {WAN_DEVICE};"
    f" tc filter show dev {WAN_DEVICE} ingress;"
    f" tc filter show dev {WAN_DEVICE} egress;"
    " logread | grep -v tailscaled | tail -n 40; } 2>&1"
)
# How long a LAN client that is not set up is left before it asks for
# its lease again: every request starts its DHCP client over, and a
# router that is slow to answer would never see one through if asked
# more often.
RENEW_INTERVAL = 30.0
# How long wan6 stays up, settled, before the datapath counts as up.
# After a dial, wan6 went down and up once more 1 to 4 s after it first
# came up, settled already: odhcp6c started its DHCPv6 exchange over.
# The router then has no IPv6 route out, and the firewall reloads after
# it (runs 46993273102, 47042870890, 47518900393).
WAN6_STEADY = 10
# netifd runs the hotplug handlers of interface events one event at a
# time, under this command line. After a dial the firewall reloads for
# wan and for every change of wan6, and each reload restarts miniupnpd,
# whose chains stay empty until it has read its leases back.
IFACE_HOTPLUG = "/sbin/hotplug-call iface"
# Polls in a row that find none of them: netifd starts the next event's
# handlers as soon as the last ones end.
QUIET_POLLS = 3

# The proxy in the tests: the socks5 exit on the emulated internet is
# the only node; PROXIED_TARGET goes through it, and so does the
# Releases stand-in, as GitHub does for an administrator whose ISP
# reaches it badly (r4s-release-pipeline D4); everything else goes
# direct. DNS goes to the resolver the ISP hands out. Debug logging
# leaves the most for a failed test's report. honk drops new flows to a
# node its health check finds dead, so the check asks the emulated
# internet's HTTP server through the node rather than a public URL it
# does not serve.
PROXIED = (*PROXIED_TARGET, RELEASES[1])
# The proxy's model on the router (proxy-engine D2), the file the tests
# write it to, its engine, and the backend the engine renders for
# (/etc/config/orbyt-proxy, sing-box-backend D2).
PROXY_MODEL_DIR = "/etc/orbyt-proxy"
PROXY_MODEL_FILE = f"{PROXY_MODEL_DIR}/proxy.toml"
PROXY_ENGINE = "/usr/bin/orbyt-proxy"
PROXY_SELECTION = "orbyt-proxy.proxy.backend"
# The model's own node: the socks5 exit.
PROXY_EXIT = f"socks5://{PROXY[0]}:{PROXY_PORT}#exit"


# The einat release the package pins.
NAT_RELEASE = feed_variable("net/einat", "PKG_VERSION")


# The backend's API in the tests, the model's api (honk's native API,
# sing-box's own): token mode, the only one the model has, on every
# address of the router; the zones' input policies leave it to the LAN.
NATIVE_API_PORT = 9527
# The status native_api returns for no answer at all, which curl prints
# as 000.
NO_ANSWER = 0
NATIVE_API_TOKEN = "orbyt-test-native-api-token-0123456789"  # noqa: S105 # the tests' own
# The name a TLS proxy would serve the API under, and its page's
# origin.
PROXIED_HOST = "proxy.example"
PROXIED_ORIGIN = f"https://{PROXIED_HOST}"
NATIVE_API = f"""
[api]
listen = "0.0.0.0:{NATIVE_API_PORT}"
secret = "{NATIVE_API_TOKEN}"
ui = true
allowed_hosts = ["{PROXIED_HOST}"]
"""


# Whether a backend's queue is bound by a socket of process $pid: the
# queue's peer port names a netfilter netlink socket (/proc/net/netlink:
# protocol 12), whose inode the process holds among its descriptors.
# honk's queue is 320, sing-box's 100 (sing-box-backend D3).
HONK_QUEUE = 320
SING_BOX_QUEUE = 100
QUEUE_OWNED = (
    "port=$(awk -v queue=$queue '$1 == queue { print $2 }'"
    " /proc/net/netfilter/nfnetlink_queue)"
    ' && inode=$(awk -v port="$port"'
    " '$2 == 12 && $3 == port { print $10 }' /proc/net/netlink)"
    ' && [ -n "$inode" ] && ls -l /proc/$pid/fd | grep -q "socket:\\[$inode\\]"'
)


def tc_programs(router: Router, device: str) -> list[JSONObject]:
    """Return bpftool's records of ``device``'s tc hook programs.

    The records are in run order.

    Each names its hook ("kind": "tcx/ingress", "clsact/egress", ...)
    and its program ("name", a cls_bpf filter's own), with the program's
    id ("prog_id" on tcx, "id" on clsact).
    """
    (shown,) = json.loads(router.run(f"bpftool -j net show dev {device}"))
    return cast("list[JSONObject]", shown["tc"])


def hooks(router: Router, device: str) -> dict[str, list[str]]:
    """Return the BPF programs on ``device`` by hook, in run order.

    A hook is named like "tcx/ingress".
    """
    found: dict[str, list[str]] = defaultdict(list)
    for program in tc_programs(router, device):
        found[program["kind"]].append(program["name"])
    return dict(found)


def _honk_ready(router: Router, pid: str) -> bool:
    """Return whether the honk of ``pid`` has set up its datapath.

    That is its programs on br-lan and on the WAN, if the router has a
    default route, its NFQUEUE table and its own binding of the queue: a
    honk that is stopping keeps its programs for a while, a new one
    installs its table a moment after its programs, and a honk that was
    killed leaves its table behind (fail-closed) without a queue.
    """
    return (
        hooks(router, "br-lan") == HONK_LAN_L2
        and router.returncode(HONK_HOLDS_WAN) == 0
        and router.returncode(f"nft list table {HONK_NFQUEUE_TABLE} >/dev/null") == 0
        and router.returncode(f"pid={pid} queue={HONK_QUEUE}; {QUEUE_OWNED}") == 0
    )


def _sing_box_ready(router: Router, pid: str) -> bool:
    """Return whether the sing-box of ``pid`` has set up its datapath.

    That is its TUN up and its table (its init's ``holds``), its own
    binding of its queue (pre-match) and its DNS listener: a sing-box
    that is starting opens them one after the other.
    """
    return (
        router.returncode("/etc/init.d/sing-box holds") == 0
        and router.returncode(f"pid={pid} queue={SING_BOX_QUEUE}; {QUEUE_OWNED}") == 0
        and router.returncode(f"ss -Hlnup | grep -q '127.0.0.1:5353 .*pid={pid},'") == 0
    )


@dataclass(frozen=True, slots=True)
class Backend:
    """A backend of the proxy, as the tests find it on the router.

    The tests run against one, ``BACKEND`` (sing-box-backend D9).
    """

    # Its service's name, which its rc.d links, its health check and the
    # proxy's selection (PROXY_SELECTION) take.
    name: str
    # The file its process runs, by which busybox's pidof finds that
    # process alone: by its name pidof would also find the jail procd
    # runs it in, which takes the service's name (sing-box's).
    program: str
    # The command that prints its version, and the release it prints.
    version: str
    release: str
    # Its configuration, where the engine renders it.
    rendered: str
    # The file it holds open in its data directory, on the data disk and
    # in RAM (/var/lib, which the kernel names by /var's target, /tmp).
    state: Mapping[str, str]
    # A command that succeeds while any of its datapath is left, and one
    # that shows its datapath, for a failed wait's notes.
    left: str
    shown: str
    # Its programs on the tc hooks: of a bridge of the LAN side (br-lan,
    # podman0), of a device of it without Ethernet headers (tailscale0,
    # wg0), and of the WAN. sing-box puts none anywhere.
    lan_bridge: Mapping[str, list[str]]
    lan_tunnel: Mapping[str, list[str]]
    wan: Mapping[str, list[str]]
    # Its own nftables table.
    table: str
    # The lifelines it tells by their processes or their users: sing-box
    # tells the DHCP clients by their ports alone (sing-box-backend D3).
    lifelines: tuple[str, ...]
    # Whether the process of a pid has set up its datapath.
    ready: Callable[[Router, str], bool]
    # Its web UI's path under its API's address.
    web_ui: str

    @property
    def service(self) -> str:
        """Return its init script."""
        return f"/etc/init.d/{self.name}"

    @property
    def healthcheck(self) -> str:
        """Return its check for orbyt-healthcheck."""
        return health_check(f"50-{self.name}")

    @property
    def log(self) -> str:
        """Return the command that shows the end of its log.

        Its debug lines are left out: the test configuration turns them
        on, and they bury the rest (honk writes " DEBUG ", sing-box
        "DEBUG[<seconds>]").
        """
        return f"logread -e {self.name} | grep -v -E ' DEBUG( |\\[)' | tail -n 40"


HONK = Backend(
    name="honk",
    program="/usr/bin/honk-core",
    version="honk-core --version",
    # The release the package pins, as honk names it: its tag without
    # the v (the package's version spells it as apk does, which honk
    # does not).
    release=feed_variable("net/honk", "HONK_TAG").removeprefix("v"),
    rendered="/etc/honk/config.dae",
    state=frozendict(
        {
            "data disk": f"{MOUNT}/honk/state/honk.db",
            "RAM": scratch("lib/honk/state/honk.db"),
        }
    ),
    left=HONK_PROGRAMS_LEFT,
    shown="bpftool net show",
    lan_bridge=HONK_LAN_L2,
    lan_tunnel=HONK_LAN_L3,
    wan=HONK_WAN,
    table=HONK_NFQUEUE_TABLE,
    lifelines=LIFELINES,
    ready=_honk_ready,
    web_ui="/ui/",
)
SING_BOX = Backend(
    name="sing-box",
    program="/usr/bin/sing-box",
    version="sing-box version",
    release=feed_variable("net/sing-box", "PKG_VERSION"),
    rendered="/etc/sing-box/config.json",
    state=frozendict(
        {
            "data disk": f"{MOUNT}/sing-box/cache.db",
            "RAM": scratch("lib/sing-box/cache.db"),
        }
    ),
    left=SING_BOX_LEFT,
    shown=f"ip link show dev {SING_BOX_TUN}; nft list tables; ip rule show; true",
    lan_bridge=frozendict(),
    lan_tunnel=frozendict(),
    wan=frozendict(),
    table=SING_BOX_TABLE,
    lifelines=("ntpd", "dnsmasq", "tailscaled", "cloudflared"),
    ready=_sing_box_ready,
    web_ui="/dashboard/",
)
BACKENDS = frozendict({backend.name: backend for backend in (SING_BOX, HONK)})
# The variable that names the backend under test: CI's proxy suite runs
# the proxy's tests against honk, every other suite against sing-box.
BACKEND_ENV = "ORBYT_PROXY_BACKEND"


def backend_under_test(environ: Mapping[str, str] = os.environ) -> Backend:
    """Return the backend $ORBYT_PROXY_BACKEND names.

    That is sing-box, the router's default, where it names none.
    """
    name = environ.get(BACKEND_ENV) or SING_BOX.name
    try:
        return BACKENDS[name]
    except KeyError:
        msg = f"${BACKEND_ENV} is {name!r}: the proxy's backends are " + (
            " and ".join(BACKENDS)
        )
        raise LookupError(msg) from None


BACKEND = backend_under_test()


def proxy_model(
    proxied: Sequence[str] = PROXIED,
    domains: Sequence[str] = (),
    *,
    fallback: str = "direct",
    nodes: Sequence[str] = (PROXY_EXIT,),
    subscriptions: Mapping[str, str] = frozendict(),
) -> str:
    """Return the proxy's test model, proxying ``proxied``.

    ``proxied`` (addresses) go through the proxy.
    ``domains`` (and their subdomains) go through the proxy too. A
    domain rule leaves the route of a new direct UDP flow open until
    honk has seen its first packet, which waits in honk's queue
    (NFQUEUE) for honk's decision. The rest goes the ``fallback`` way:
    "proxy" sends everything through the proxy. The proxy's group
    holds the own ``nodes`` (share links) and those of the
    ``subscriptions`` (name to URL).
    """
    sources = "".join(
        f"\n[[subscription]]\nname = {json.dumps(name)}\nurl = {json.dumps(url)}\n"
        for name, url in subscriptions.items()
    ) + "".join(f"\n[[node]]\nlink = {json.dumps(link)}\n" for link in nodes)
    rules = "".join(
        f'\n[[route.rule]]\n{key} = {json.dumps(list(values))}\nto = "proxy"\n'
        for key, values in (("domain_suffix", domains), ("ip", proxied))
        if values
    )
    return f"""\
[general]
log_level = "debug"
check_interval = "10m"
check_url = "http://{DIRECT_TARGET[0]}:{HTTP_PORT}/"
{sources}
[[group]]
name = "proxy"
nodes = [{{}}]

[route]
final = "{fallback}"
{rules}
[dns]
final = "isp"

[[dns.server]]
name = "isp"
address = "udp://{RESOLVER[0]}:{DNS_PORT}"
"""


PROXY_MODEL = proxy_model()


def native_api(
    source: Netns,
    address: str,
    path: str,
    *,
    token: str | None = NATIVE_API_TOKEN,
    options: Sequence[str] = (),
) -> tuple[int, str]:
    """Ask the backend's API at ``address`` from ``source`` over HTTP.

    ``address`` is the router's; ``options`` are curl's, such as a
    request's headers.
    Return the HTTP status and the body; the status is NO_ANSWER when
    no answer came at all.
    """
    header = () if token is None else ("-H", f"Authorization: Bearer {token}")
    # curl fails without an answer, and prints the status 000 then. It
    # takes the encodings a browser takes: honk stores its web UI
    # compressed.
    result = process.result(
        *source.argv(
            "curl",
            *("-s", "--compressed", "-m", "10", "-w", "\\n%{http_code}"),
            *header,
            *options,
            f"http://{address}:{NATIVE_API_PORT}{path}",
        )
    )
    body, _, status = result.stdout.rpartition("\n")
    return int(status), body


# sing-box's API (sing-box-backend D8) is gRPC, which a page calls as
# gRPC-Web; its text form carries the frames base64-encoded. A method
# without an argument takes an empty message, a frame of five zero
# bytes; a trailer frame's flags have the high bit.
SING_BOX_API = "daemon.StartedService"
EMPTY_MESSAGE = base64.b64encode(bytes(5)).decode()
TRAILER = 0x80
# The gRPC statuses the tests expect.
GRPC_OK = 0
GRPC_UNAUTHENTICATED = 16


def sing_box_api(
    source: Netns, address: str, method: str, *, token: str | None = NATIVE_API_TOKEN
) -> tuple[int | None, bytes]:
    """Call ``method`` of sing-box's API at ``address`` from ``source``.

    ``address`` is the router's, and the method takes no argument.
    Return the gRPC status and the answer's message; the status is None
    when no answer came at all.
    """
    header = () if token is None else ("-H", f"Authorization: Bearer {token}")
    result = process.result(
        *source.argv(
            "curl",
            *("-s", "-i", "-m", "10", *header),
            *("-H", "Content-Type: application/grpc-web-text", "-H", "X-Grpc-Web: 1"),
            *("--data-raw", EMPTY_MESSAGE),
            f"http://{address}:{NATIVE_API_PORT}/{SING_BOX_API}/{method}",
        )
    )
    if result.returncode != 0:
        return None, b""
    head, body = re.split(r"\r?\n\r?\n", result.stdout, maxsplit=1)
    # Each frame is base64 of its own, padded: a run up to its padding.
    runs = re.findall(r"[^=]+=*", body.strip())
    data = b"".join(base64.b64decode(run) for run in runs)
    # A failure without a message has its status among the headers.
    trailer, message = head, b""
    while data:
        flags, length = data[0], int.from_bytes(data[1:5])
        frame, data = data[5 : 5 + length], data[5 + length :]
        if flags & TRAILER:
            trailer = frame.decode()
        else:
            message += frame
    status = re.search(r"(?im)^grpc-status:\s*(\d+)", trailer)
    if status is None:
        msg = f"no gRPC status in {result.stdout!r}"
        raise LookupError(msg)
    return int(status[1]), message


def wan_holds(
    shown: Mapping[str, list[str]], *components: Mapping[str, list[str]]
) -> bool:
    """Return whether a device holds ``components``' programs alone.

    ``shown`` is the device's programs by hook (``hooks``). On each hook
    einat's program, if einat is among ``components``, runs first, and
    the others' after it in either order (network/tc-hook-order): qosify
    and honk attach after the programs already there, so their order is
    the order they came in.
    """
    wanted: dict[str, list[str]] = defaultdict(list)
    for component in components:
        for hook, names in component.items():
            wanted[hook] += names
    if shown.keys() != wanted.keys():
        return False
    for hook, names in shown.items():
        first = EINAT.get(hook, []) if EINAT in components else []
        if names[: len(first)] != first or sorted(names) != sorted(wanted[hook]):
            return False
    return True


def proxy_pid(router: Router) -> str:
    """Return the pid of the backend's running process, or ""."""
    return router.run(f"pidof {BACKEND.program} || true")


def wan_datapath(router: Router) -> tuple[Mapping[str, list[str]], ...]:
    """Return what pppoe-wan should hold now.

    That is einat's and qosify's programs, and the backend's while it
    runs.
    """
    if proxy_pid(router):
        return (EINAT, QOSIFY, BACKEND.wan)
    return (EINAT, QOSIFY)


def as_lifeline(router: Router, name: str) -> str:
    """Return a command running uclient-fetch as the lifeline ``name``.

    It runs a copy of uclient-fetch named after the lifeline's process,
    as the lifeline's user if it has one of its own: honk tells a
    lifeline by its process's name, sing-box by its program's file name
    or its user. What the command fetches is that lifeline's traffic:
    direct, whatever the proxy's configuration says (honk-router-traffic
    D2). It is the router's direct path where the rules send the target
    through the proxy. The command takes uclient-fetch's arguments.
    """
    directory = scratch("lifeline")
    path = f"{directory}/{name}"
    router.run(f'mkdir -p {directory} && cp "$(command -v uclient-fetch)" {path}')
    user = LIFELINE_USERS.get(name)
    if user is None:
        return path
    # busybox's start-stop-daemon runs the program itself, in the
    # foreground, with its status.
    return f"start-stop-daemon -S -c {user} -x {path} --"


def interface(router: Router, name: str) -> JSONObject:
    """Return netifd's status of a logical interface."""
    return cast("JSONObject", json.loads(router.run(f"ifstatus {name}")))


def is_wan6_settled(status: JSONObject) -> bool:
    """Return whether wan6 holds the delegated prefix and a WAN address.

    The address is odhcp6c's, in the prefix the ISP advertises.
    """
    advertised = ipaddress.IPv6Network(WAN_PREFIX)
    return bool(status.get("ipv6-prefix")) and any(
        ipaddress.IPv6Address(entry["address"]) in advertised
        for entry in status.get("ipv6-address", ())
    )


def is_wan6_steady(status: JSONObject) -> bool:
    """Return whether wan6 has settled and been up WAN6_STEADY s.

    Settled is not enough: wan6 can go down and up once more after it
    settled, and its uptime starts again with that.
    """
    return is_wan6_settled(status) and int(status.get("uptime", 0)) >= WAN6_STEADY


def is_iface_hotplug_running(lines: str) -> bool:
    """Return whether an interface event's hotplug handlers run.

    ``lines`` is every process's command line, one a line.
    """
    return any(IFACE_HOTPLUG in line for line in lines.splitlines())


def _usable_addresses(shown: str) -> tuple[str, str] | None:
    """Return the IPv4 and global IPv6 address ``ip -o addr`` shows.

    The result is None until both are usable.

    An IPv6 address is usable once duplicate address detection is done
    with it (no longer tentative); before, no connection can take it as
    its source.
    """
    lines = shown.splitlines()
    addresses = [
        line.split()[3].split("/")[0] for line in lines if " tentative " not in line
    ]
    ipv4 = [a for a in addresses if ":" not in a]
    ipv6 = [
        a
        for a in addresses
        if ":" in a and ipaddress.IPv6Address(a) in DELEGATED_PREFIX
    ]
    return (ipv4[0], ipv6[0]) if ipv4 and ipv6 else None


def lan_addresses(client: Netns) -> tuple[str, str] | None:
    """Return a LAN client's IPv4 and global IPv6 address.

    The result is None until it can use both.
    """
    return _usable_addresses(client.run("ip", "-o", "addr", "show", "dev", "eth0"))


def dhcp_leases(router: Router) -> dict[str, int]:
    """Return the router's DHCP leases.

    Each client's hostname maps to when its lease ends.
    """
    leases = {}
    for line in router.run("cat /tmp/dhcp.leases").splitlines():
        match line.split():
            case [expiry, _, _, hostname, *_]:
                leases[hostname] = int(expiry)
            case _:
                pass
    return leases


def _session(router: Router, isp: ISP, other_than: Session | None) -> Session | None:
    # ifup reloads netifd first, which can leave a slow router's netifd
    # without an answer for a while (CI's run 38138320189): no answer is
    # no session yet.
    shown = router.try_run("ifstatus wan")
    if shown is None:
        return None
    status = cast("JSONObject", json.loads(shown))
    addresses = status.get("ipv4-address") or []
    if not status.get("up") or not addresses:
        return None
    peer = str(addresses[0]["address"])
    if other_than is not None and peer == other_than.peer:
        return None
    return isp.session(peer)


def _wait_session(router: Router, isp: ISP, other_than: Session | None) -> Session:
    return until(
        lambda: _session(router, isp, other_than),
        timeout=ONLINE_TIMEOUT,
        what="PPP session",
    )


def _dial_in(router: Router, network: Network) -> tuple[dict[str, int], float]:
    """Push the ISP's account to the router and bring its WAN up.

    Return the leases the router held then, and when the LAN clients
    asked for theirs again.

    The LAN clients announce themselves again, as they would to a router
    that has come back: a lease renewal (with their hostname) and a
    router solicitation. A router back at its snapshot still holds their
    leases from the boot, which count once renewed; a reset one holds
    none.
    """
    user, password = map(shlex.quote, LOGIN)
    router.run(
        f"uci set network.wan.username={user}"
        f" && uci set network.wan.password={password}"
        " && uci commit network && ifup wan"
    )
    stale = dhcp_leases(router)
    asked = time.monotonic()
    for name in LAN_CLIENTS:
        network.renew(name)
    return stale, asked


def _part(title: str, read: Callable[[], str | None]) -> str:
    """Return ``title`` and what ``read`` returns.

    If it returned nothing, say why.
    """
    try:
        shown = read()
    # A report of a failure must not fail itself: any error is shown
    # instead.
    except Exception as error:  # noqa: BLE001
        shown = f"({type(error).__name__}: {error})"
    return f"--- {title}\n{'(no answer)' if shown is None else shown}"


@dataclass(slots=True)
class Online:
    """The router dialed in at the ISP, its LAN clients configured."""

    router: Router
    isp: ISP
    network: Network
    session: Session
    recovery: float = 0.0
    # The leases the LAN clients held when the router came back, which
    # they renew, and when each client last asked for its lease.
    stale_leases: dict[str, int] = field(default_factory=dict, repr=False)
    asked: dict[str, float] = field(default_factory=dict, repr=False)

    @classmethod
    def dial(cls, router: Router, isp: ISP, network: Network) -> Self:
        """Push the credentials and wait until the router is online.

        The router has just jumped back to its snapshot (_dial_in).
        """
        stale, asked = _dial_in(router, network)
        online = cls(
            router,
            isp,
            network,
            _wait_session(router, isp, None),
            stale_leases=stale,
            asked=dict.fromkeys(LAN_CLIENTS, asked),
        )
        online.wait_datapath()
        return online

    def dial_again(self) -> Session:
        """Push the credentials again; wait until the router is online.

        The router forgot them with a factory reset (_dial_in). Return
        the old session, which ended with it.
        """
        self.stale_leases, asked = _dial_in(self.router, self.network)
        self.asked = dict.fromkeys(LAN_CLIENTS, asked)
        return self.reconnected()

    def let_internet_through(self) -> None:
        """Let the emulated internet past dnsmasq's rebind protection.

        Its addresses are documentation ranges, which the protection
        counts as private; an operator lets a local domain through the
        same way. The domains are those of its servers' names
        (internet.SERVERS) and of Cloudflare's edge.

        dnsmasq restarts to take it after the reload has returned, the
        old instance listening meanwhile, so this waits for the router
        to answer a LAN query with an address the protection held back
        (DNS to a private address passes the proxy natively).
        """
        named = (*SERVERS, *CLOUDFLARE_EDGE)
        domains = sorted({name.split(".", 1)[1] for name, _ in named})
        self.router.run(
            " && ".join(
                f"uci add_list dhcp.@dnsmasq[0].rebind_domain={domain}"
                for domain in domains
            )
            + " && uci commit dhcp && /etc/init.d/dnsmasq reload"
        )
        until(
            lambda: self.resolved(DIRECT_NAME) == [DIRECT_TARGET[0]],
            timeout=ONLINE_TIMEOUT,
            what=f"{DIRECT_NAME} resolved by dnsmasq with the exception",
        )

    def resolved(self, name: str) -> list[str]:
        """Return the router's answers to a LAN client asking ``name``.

        There are none while the router restarts.
        """
        try:
            seen = self.client().probe("resolve", name, "--server", self.router.address)
        except subprocess.CalledProcessError:
            return []
        return cast("list[str]", seen["answers"])

    @property
    def wan_address(self) -> str:
        """The address the ISP gave the router."""
        return self.session.peer

    def client(self, name: str = "client-a") -> Netns:
        """Return a LAN client's namespace."""
        return self.network[name]

    def addresses(self, name: str = "client-a") -> tuple[str, str]:
        """Return a LAN client's IPv4 and global IPv6 addresses."""
        found = lan_addresses(self.client(name))
        if found is None:
            msg = f"{name} has no addresses"
            raise LookupError(msg)
        return found

    def router_addresses(self) -> tuple[str, str]:
        """Return the router's LAN IPv4 and global IPv6 addresses."""
        found = _usable_addresses(self.router.run("ip -o addr show dev br-lan"))
        if found is None:
            msg = "the router has no usable LAN addresses"
            raise LookupError(msg)
        return found

    def reboot(self, *, while_off: Callable[[], object] | None = None) -> None:
        """Reboot the router and wait until it is online again.

        The wait includes the LAN clients.

        ``while_off`` changes hardware while the router is off
        (Router.reboot).
        """
        self.router.reboot(while_off=while_off)
        self.reconnected()

    def redial(self) -> Session:
        """End the session from the ISP side; wait until online again.

        Return the old session.
        """
        self.isp.hang_up(self.session)
        return self.reconnected()

    def reconnected(self) -> Session:
        """Wait for a new session and the datapath; return the old one.

        The old session has ended.

        ``recovery`` is then how long einat, qosify and the running
        backend took to attach to the new pppoe-wan (wan_datapath),
        counted from the session coming up.
        """
        previous = self.session
        self.session = _wait_session(self.router, self.isp, previous)
        self.wait_datapath()
        return previous

    def wait_datapath(self) -> None:
        """Wait until the datapath and the LAN clients are up.

        That is einat and qosify on pppoe-wan, and the backend's WAN
        programs while it runs, the delegated prefix and wan6's address
        from the ISP's advertisement, held WAN6_STEADY s, the handlers
        of the interface events done, and the LAN clients.
        """
        start = time.monotonic()
        until(
            lambda: wan_holds(
                hooks(self.router, WAN_DEVICE), *wan_datapath(self.router)
            ),
            timeout=ONLINE_TIMEOUT,
            what="einat, qosify and the running backend on pppoe-wan",
            notes=lambda: [
                f"{WAN_DEVICE} holds {hooks(self.router, WAN_DEVICE)}",
                self.router.run(WAN_STATE),
            ],
        )
        self.recovery = time.monotonic() - start
        until(
            lambda: (
                set(EINAT_RULE.findall(self.router.run("nft list ruleset")))
                == {"nat", "rule"}
            ),
            timeout=ONLINE_TIMEOUT,
            what="einat's firewall rules",
        )
        until(
            lambda: is_wan6_steady(interface(self.router, "wan6")),
            timeout=ONLINE_TIMEOUT,
            what=f"delegated prefix and the ISP's advertisement for {WAN6_STEADY} s",
            notes=lambda: [self.router.run("ifstatus wan6")],
        )
        self._wait_hotplug()
        for name in LAN_CLIENTS:
            until(
                lambda n=name: self._is_lan_ready(n),
                timeout=ONLINE_TIMEOUT,
                what=f"{name} addresses and routes",
                every=3,
            )

    def _wait_hotplug(self) -> None:
        """Wait until no interface event's hotplug handlers run.

        That is QUIET_POLLS polls in a row, a second apart.
        """
        quiet = 0

        def is_done() -> bool:
            nonlocal quiet
            running = is_iface_hotplug_running(command_lines(self.router))
            quiet = 0 if running else quiet + 1
            return quiet >= QUIET_POLLS

        until(
            is_done,
            timeout=ONLINE_TIMEOUT,
            what="the interface events' hotplug handlers done",
            notes=lambda: [
                line
                for line in command_lines(self.router).splitlines()
                if IFACE_HOTPLUG in line
            ],
        )

    def _is_lan_ready(self, name: str) -> bool:
        """Return whether a LAN client is ready.

        A client is ready once it is set up and the router knows it.

        That is: its addresses, an IPv6 default route, and a lease at
        the router, with its hostname, newer than the one it had to
        renew. A client that is not there yet asks again, as a host does
        when it (re)attaches: a router solicitation, and a lease renewal
        once its last request had time.
        """
        client = self.client(name)
        lease = dhcp_leases(self.router).get(name)
        if (
            lan_addresses(client)
            and client.run("ip", "-6", "route", "show", "default")
            and lease is not None
            and lease > self.stale_leases.get(name, 0)
        ):
            return True
        client.probe("solicit-router", "eth0")
        if time.monotonic() - self.asked.get(name, 0.0) > RENEW_INTERVAL:
            self.network.renew(name)
            self.asked[name] = time.monotonic()
        return False

    def state(self) -> str:
        """Return the datapath's state as text (failure-diagnostics D3).

        It goes into a failure's report.

        Each part is read on its own, and one that cannot be read says
        why. The router is asked first whether it answers at all, so
        that a router that does not costs seconds, not a connection's
        wait for each of its parts (test-fidelity D10).
        """
        parts = [
            _part(
                f"{name}$ {' '.join(command)}", partial(self.client(name).run, *command)
            )
            for name in LAN_CLIENTS
            for command in CLIENT_STATE
        ]
        if self.router.is_reachable():
            parts += [
                _part(f"router$ {command}", partial(self.router.try_run, command))
                for command in (*ROUTER_STATE, BACKEND.log)
            ]
        else:
            parts.append(
                f"--- router\n(no new connection within {REACHABLE_TIMEOUT} s)"
            )
        parts += [
            _part("ISP sessions", lambda: "\n".join(map(str, self.isp.sessions()))),
            _part("ISP pppd log", partial(self.isp.log, ISP_LOG_LINES)),
        ]
        return "\n".join(parts)


def wait_proxy(router: Router, *, replacing: str = "") -> None:
    """Wait until one process of the backend has set up its datapath.

    The process ``replacing`` does not count (Backend.ready). A wait
    that ends without it reports the backend's processes, datapath and
    log.
    """

    def is_up() -> bool:
        pid = proxy_pid(router)
        return (
            pid not in {"", replacing} and " " not in pid and BACKEND.ready(router, pid)
        )

    until(
        is_up,
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name}'s datapath",
        notes=lambda: [
            f"{BACKEND.program}: {proxy_pid(router) or 'none'}",
            router.run(BACKEND.shown),
            router.run(BACKEND.log),
        ],
    )


def wait_proxy_gone(router: Router) -> None:
    """Wait until the backend is gone.

    That is its process and its datapath: procd stops it in the
    background, and a honk that is stopping keeps its programs for a
    while.
    """
    until(
        lambda: not proxy_pid(router) and router.returncode(BACKEND.left) != 0,
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name} gone",
        notes=lambda: [
            f"{BACKEND.program}: {proxy_pid(router) or 'none'}",
            router.run(BACKEND.shown),
            router.run(
                "ubus call service list"
                f" {shlex.quote(json.dumps({'name': BACKEND.name}))}; true"
            ),
        ],
    )


def proxy_state(router: Router) -> str | None:
    """Return where the backend's running process keeps its state.

    The place is told by the file it holds open there.
    """
    files = router.run(
        f'pid=$(pidof {BACKEND.program}) && ls -l "/proc/${{pid}}/fd" || true'
    )
    return next(
        (place for place, path in BACKEND.state.items() if f"-> {path}" in files),
        None,
    )


def proxy_triggered(router: Router) -> list[dict[str, object]]:
    """Return procd's trigger commands for the backend yet to end.

    The data disk's mount and unmount queue them (move_state).
    """
    return [
        command
        for command in router.trigger_commands()
        if BACKEND.service in str(command["command"])
    ]


def proxy_on(router: Router, place: str) -> None:
    """Wait until the backend has set up its datapath.

    Its state must be in ``place``, with no restart of it queued: the
    data disk's mount and unmount restart it through procd's triggers,
    which may run after the mount or the unmount shows.
    """
    until(
        lambda: proxy_state(router) == place and not proxy_triggered(router),
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name} with its state in {place}",
    )
    wait_proxy(router)


def proxy_start(router: Router, model: str = PROXY_MODEL) -> None:
    """Install ``model`` as the proxy's; enable and restart the backend.

    The backend under test is selected first. The model replaces every
    file of the model's directory, and the engine renders the backend's
    configuration from it before the restart, failing as it fails. Wait
    for the restarted backend.
    """
    running = proxy_pid(router)
    router.run(
        f"uci set {PROXY_SELECTION}={BACKEND.name} && uci commit orbyt-proxy"
        f" && rm -f {PROXY_MODEL_DIR}/*.toml"
        f" && umask 077 && printf %s {shlex.quote(model)} >{PROXY_MODEL_FILE}"
        f" && {PROXY_ENGINE} render"
        f" && {BACKEND.service} enable && {BACKEND.service} restart"
    )
    wait_proxy(router, replacing=running)


def proxy_rendered(router: Router, model: str | Mapping[str, str]) -> str:
    """Return the backend's configuration rendered from ``model``.

    ``model`` is one file's text, or the text of each file by name. The
    engine renders it in a directory of its own, with the backend's
    check, and leaves the router's model and configuration as they are.
    """
    files = {"proxy.toml": model} if isinstance(model, str) else model
    written = "".join(
        f' && printf %s {shlex.quote(text)} >"$dir/{name}"'
        for name, text in files.items()
    )
    output = f'"$dir/out/{BACKEND.rendered.rpartition("/")[2]}"'
    return router.run(
        f"dir=$(mktemp -d) && umask 077{written}"
        f' && {PROXY_ENGINE} --model "$dir" --backend {BACKEND.name}'
        f" --output {output} render"
        f' && cat {output}; status=$?; rm -rf "$dir"; exit $status'
    )


def honk_start_raw(router: Router, config: str) -> None:
    """Run honk with ``config``, written on the router, and no model.

    Without a model honk's start renders nothing, and honk runs the
    configuration that is there. Enable and restart honk, and wait for
    the restarted honk.
    """
    running = proxy_pid(router)
    router.run(
        f"rm -f {PROXY_MODEL_DIR}/*.toml"
        f" && umask 077 && printf %s {shlex.quote(config)} >{HONK.rendered}"
        f" && {HONK.service} enable && {HONK.service} restart"
    )
    wait_proxy(router, replacing=running)


def proxy_stop(router: Router) -> None:
    """Stop and disable the backend; return once it is gone."""
    router.run(f"{BACKEND.service} stop && {BACKEND.service} disable")
    wait_proxy_gone(router)
