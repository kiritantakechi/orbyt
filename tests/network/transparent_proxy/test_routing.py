"""network/transparent-proxy: the proxy on the LAN side and the WAN.

The proxy's backend, sing-box or honk (proxy.BACKEND), splits traffic by
rule into direct and proxied, the LAN's and the router's own. It runs
with the configuration the engine renders from the test model
(proxy.PROXY_MODEL): the socks5 exit on the emulated internet is its
only node, PROXIED_TARGET goes through it, everything else goes direct.
The router's lifelines go direct under a configuration that proxies
everything. These tests hold for either backend; test_honk.py and
test_sing_box.py have those of each one's own datapath.
"""

import ipaddress
import json
import re
import shlex
import signal
import subprocess
import time
import tomllib
from typing import TYPE_CHECKING, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_ORBYT_PROXY, page_answer
from orbyt_tests.device.shell import SSH_PORT
from orbyt_tests.model.poll import holds, until
from orbyt_tests.sandbox.topology import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.proxy import (
    BACKEND,
    DIRECT_DOMAIN,
    EACH_BACKEND,
    LISTED_DOMAIN_MODEL,
    LISTED_MODEL,
    OTHER,
    PROXIED,
    PROXIED_DOMAIN,
    PROXY_ENGINE,
    PROXY_MODEL_FILE,
    PROXY_TIMEOUT,
    REFUSED_MODEL,
    SHIPPED_MODEL_DIR,
    as_lifeline,
    proxy_acted,
    proxy_model,
    proxy_pid,
    proxy_rendered,
    proxy_start,
    proxy_stop_slowly,
    wait_proxy,
    wait_proxy_gone,
)
from orbyt_tests.services.sing_box import SING_BOX, SING_BOX_TABLE
from orbyt_tests.services.targets import fetched, own_ipv6, udp_answer
from orbyt_tests.services.vpn import WG_PORT, WireGuard

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "network/transparent-proxy"
# The requirement on the backend's configuration, and on sing-box's TUN.
CONFIGURATION = "Configuration from the proxy's model"
RELOAD = "A reload hands over what changed"
# How long a backend that is told to reload takes to do so, in seconds.
RELOADED = 5
# The port the WireGuard interface listens on once it is changed.
MOVED_PORT = WG_PORT + 1
# The LAN connections to the router that must all be answered: one a
# second to each service at each address, for a minute (honk #456
# refused some of them).
ROUTER_CONNECTIONS = 60
# What the router's SSH server (dropbear) says first: its protocol
# version.
SSH_BANNER = "SSH-2.0-"
# Connections to a target that answers each at once and closes it, and
# the seconds between two of them. After two, honk keeps a connection
# to the target ready for the next client; the target answers and
# closes that one as it is made, and honk gave it to the next client
# all the same, who read an answer made the pause before (honk #585).
ANSWERED_CONNECTIONS = 6
ANSWERED_PAUSE = 3
# How much older than its connection an answer may be: a connection
# honk made ready as the client connects is the client's to take, the
# target's close still on its way.
ANSWERED_SLACK = 1.0


@pytest.fixture
def proxy_everything(proxy_restored: Online) -> Online:
    """Run the backend with rules that proxy every target."""
    proxy_start(proxy_restored.router, proxy_model(fallback="proxy"))
    return proxy_restored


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
        assert fetched(router, target)["address"] == node, target


@spec(
    CAPABILITY,
    "Router-originated traffic split by rule",
    "Router accesses a direct target",
)
def test_router_traffic_to_a_direct_target_goes_direct(proxy: Online) -> None:
    router = proxy.router
    assert fetched(router, DIRECT_TARGET[0])["address"] == proxy.wan_address
    seen = ipaddress.IPv6Address(fetched(router, DIRECT_TARGET[1])["address"])
    assert seen in own_ipv6(router), seen


@spec(
    CAPABILITY,
    "The router's lifelines go direct",
    "Lifelines under a configuration that proxies everything",
)
def test_the_router_s_lifelines_go_direct(proxy_everything: Online) -> None:
    online = proxy_everything
    router = online.router
    # Everything else goes through the node, the direct target too.
    assert fetched(router, DIRECT_TARGET[0])["address"] == PROXY[0]
    # Each lifeline the backend tells by its process or its user:
    # sing-box tells the DHCP clients by their ports, which the router's
    # fetches do not come from.
    for name in BACKEND.lifelines:
        seen = fetched(router, DIRECT_TARGET[0], as_lifeline(router, name))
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
    with WireGuard.connect(
        online, (), router_dials=True, router_port=MOVED_PORT
    ) as tunnel:
        assert tunnel.router_endpoint() == f"{online.wan_address}:{MOVED_PORT}"


@spec(CAPABILITY, "The router's lifelines go direct", "A LAN host on WireGuard's port")
def test_a_lan_host_on_wireguard_s_port_goes_by_the_rules(proxy: Online) -> None:
    # From WireGuard's port, a target the rules leave direct answers...
    assert udp_answer(proxy, DIRECT_TARGET[0], WG_PORT) == proxy.wan_address
    # ...and one they proxy is not reached direct: the test's proxy
    # (socks5, TCP alone) carries no UDP, so the datagram goes
    # unanswered.
    assert udp_answer(proxy, PROXIED_TARGET[0], WG_PORT) is None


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
        # Pace successive connections so any pooled upstream connection
        # closed immediately by the server ages past ANSWERED_SLACK.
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
        # Pace HTTP and SSH probe rounds at one-second intervals.
        time.sleep(1)
    unanswered = [answer for answer in answers if answer[1:] != ("200", True)]
    assert not unanswered, unanswered


MAX_IN_FLIGHT_PINGS = 3


def _ping_holds(output: str) -> None:
    """Assert zero interior ICMP gaps and bounded trailing echoes."""
    transmitted = re.search(r"(\d+) packets transmitted", output)
    assert transmitted, output
    replies = re.findall(r"bytes from .* icmp_seq=(\d+) ", output)
    answered = {int(seq) for seq in replies}
    assert answered, output
    last = max(answered)
    assert answered == set(range(1, last + 1)), output
    assert int(transmitted[1]) - last <= MAX_IN_FLIGHT_PINGS, output


@spec(CAPABILITY, CONFIGURATION, "A changed model")
def test_a_changed_model_hot_reloads(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    pid = proxy_pid(router)
    # Stream 0.1 s ICMP probes continuously across the reload with zero
    # packet loss from before writing the model until one second after
    # the new rules take effect. nsenter runs ping directly so SIGINT
    # prints its summary; only trailing echoes still in flight at
    # interrupt time may lack a reply.
    output = ""
    with subprocess.Popen(
        online.client().argv("ping", "-i", "0.1", "-W", "1", DIRECT_TARGET[0]),
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ) as pings:
        try:
            # The proxied target now goes direct as well. The engine's
            # hourly update renders the changed model and reloads the
            # backend: honk takes it in its datapath, sing-box builds
            # its own anew, while the direct flow goes on in the kernel.
            model = proxy_model(
                [address for address in PROXIED if address not in PROXIED_TARGET]
            )
            router.run(
                f"umask 077 && printf %s {shlex.quote(model)} >{PROXY_MODEL_FILE}"
                f" && {PROXY_ENGINE} update"
            )
            # sing-box resets a connection that its reload meets as it
            # opens, which says nothing of the new rules: ask again.
            until(
                lambda: (
                    (seen := online.client().try_probe("tcp", PROXIED_TARGET[0]))
                    and seen["address"] == online.wan_address
                ),
                timeout=PROXY_TIMEOUT,
                what="the saved configuration in effect",
            )
            # Keep the continuous 0.1 s ping stream active for 1 s after
            # the reload completes before signalling ping for its
            # summary.
            time.sleep(1)
            pings.send_signal(signal.SIGINT)
            output, _ = pings.communicate(timeout=60)
        finally:
            if pings.poll() is None:
                pings.kill()
                pings.wait()
    _ping_holds(output)
    assert proxy_pid(router) == pid
    assert BACKEND.ready(router, pid)


def _datapath(router: Router) -> str:
    """Return what the backend's datapath is made of, by its handles.

    A TUN, a table or a program made anew gets other ones. The tables'
    counters, which count on, are left out.
    """
    tables = [f"nft --stateless -a list table {table}" for table in BACKEND.tables]
    return router.run(
        " && ".join(
            [*tables, "ip -o link show type tun", "bpftool net show dev br-lan"]
        )
    )


@spec(CAPABILITY, RELOAD, "A reload without a change")
def test_a_reload_without_a_change_leaves_the_backend_alone(proxy: Online) -> None:
    router = proxy.router
    pid = proxy_pid(router)
    datapath = _datapath(router)
    router.run(f"{BACKEND.service} reload")
    holds(
        lambda: proxy_pid(router) == pid and _datapath(router) == datapath,
        during=RELOADED,
        what="the backend's process and datapath unchanged",
    )


@spec(CAPABILITY, RELOAD, "A configuration the backend refuses")
def test_a_refused_configuration_leaves_the_backend_running(
    proxy_restored: Online,
) -> None:
    router = proxy_restored.router
    pid = proxy_pid(router)
    # The engine renders nothing over it from a model that is refused.
    said = router.run(
        f"umask 077 && printf %s {shlex.quote(REFUSED_MODEL)} >{PROXY_MODEL_FILE}"
        f" && echo '{{' >{BACKEND.rendered}"
        f" && {BACKEND.service} reload 2>&1; echo status=$?"
    )
    assert not said.endswith("status=0"), said
    holds(
        lambda: (
            proxy_pid(router) == pid
            and proxy_restored.client().probe("tcp", PROXIED_TARGET[0])["address"]
            == PROXY[0]
        ),
        during=RELOADED,
        what="the backend's process and proxied routing intact",
    )


@spec(CAPABILITY, RELOAD, "A reload between two runs of the backend")
def test_a_reload_reaches_a_backend_between_two_runs(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    ended = proxy_pid(router)
    # procd waits 5 s before it runs the backend again.
    everything = shlex.quote(proxy_model(fallback="proxy"))
    router.run(
        f"umask 077 && printf %s {everything} >{PROXY_MODEL_FILE}"
        f" && kill -KILL {ended} && {BACKEND.service} reload",
        timeout=PROXY_TIMEOUT,
    )
    wait_proxy(router, replacing=ended)
    assert online.client().probe("tcp", DIRECT_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "A start that needs nothing from the internet",
    "A list that cannot be fetched",
)
def test_a_list_that_cannot_be_fetched_holds_no_start_up(
    proxy_restored: Online,
) -> None:
    # The emulated internet has no host the lists are fetched from.
    proxy_start(proxy_restored.router, LISTED_MODEL)
    seen = proxy_restored.client().probe("tcp", PROXIED_TARGET[0])
    assert seen["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "A start that needs nothing from the internet",
    "A domain beside a list that cannot be fetched",
)
def test_a_rule_holds_for_its_domains_without_its_list(proxy_restored: Online) -> None:
    online = proxy_restored
    proxy_start(online.router, LISTED_DOMAIN_MODEL)
    target = DIRECT_TARGET[0]
    assert online.client().probe("tcp", target)["address"] == PROXY[0]
    seen = online.client().probe("http", target, "--name", f"app.{DIRECT_DOMAIN}")
    assert json.loads(cast("str", seen["body"]))["address"] == online.wan_address


@spec(CAPABILITY, CONFIGURATION, "Inspect the image")
def test_image_carries_only_a_template(proxy: Online) -> None:
    router = proxy.router
    assert BACKEND.release in router.run(BACKEND.version)
    # Its comments hold the examples, a node's share link and a
    # subscription among them: TOML reads none of them.
    template = {
        name: router.run(f"cat /rom{SHIPPED_MODEL_DIR}/{name}")
        for name in router.run(f"ls /rom{SHIPPED_MODEL_DIR}").split()
    }
    for name, text in template.items():
        assert not {"subscription", "node", "api"} & tomllib.loads(text).keys(), name
    # The engine renders it, with no subscription fetched, into a
    # configuration the backend's check takes as the service would run
    # it.
    rendered = proxy_rendered(router, template)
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
    # The proxy's page's Stop button, then its Start at boot switch.
    assert proxy_acted(router, "stop") == {"ok": True}
    assert page_answer(router, LUCI_ORBYT_PROXY, "disable") == {"ok": True}
    wait_proxy_gone(router)
    assert router.returncode(f"{BACKEND.service} enabled") != 0


@spec(CAPABILITY, "Fall back to direct when stopped", "Stop the proxy")
def test_stopping_the_proxy_falls_back_to_direct(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    proxy_stop_slowly(router)
    assert not proxy_pid(router)
    assert router.returncode(BACKEND.left) != 0, router.run(BACKEND.shown)
    for target in (DIRECT_TARGET[0], PROXIED_TARGET[0]):
        assert online.client().probe("tcp", target)["address"] == online.wan_address
        assert fetched(router, target)["address"] == online.wan_address


@spec(
    CAPABILITY,
    "Fall back to direct when stopped",
    "A backend that ends again and again",
)
def test_a_backend_is_started_again_without_a_limit(proxy: Online) -> None:
    request = json.dumps({"name": BACKEND.name})
    listed = json.loads(
        proxy.router.run(f"ubus call service list {shlex.quote(request)}")
    )
    (instance,) = listed[BACKEND.name]["instances"].values()
    # A retry of 0 is no limit: procd's default gives an instance up
    # that ended six times within the threshold.
    respawn = instance["respawn"]
    assert (respawn["timeout"], respawn["retry"]) == (5, 0), respawn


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


@spec(CAPABILITY, "Register a health check", "A backend that is not the proxy's")
def test_the_other_backend_s_check_asks_for_nothing(proxy: Online) -> None:
    router = proxy.router
    router.run(f"{OTHER.service} enable && {OTHER.service} start")
    try:
        assert router.returncode(f"pidof {OTHER.program} >/dev/null") != 0
        assert router.returncode(OTHER.healthcheck) == 0
    finally:
        router.run(f"{OTHER.service} stop && {OTHER.service} disable")
