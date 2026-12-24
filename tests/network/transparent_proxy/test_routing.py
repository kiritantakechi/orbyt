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
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.proxy import (
    BACKEND,
    EACH_BACKEND,
    PROXIED,
    PROXIED_DOMAIN,
    PROXY_ENGINE,
    PROXY_MODEL_FILE,
    PROXY_TIMEOUT,
    as_lifeline,
    proxy_model,
    proxy_pid,
    proxy_rendered,
    proxy_start,
)
from orbyt_tests.services.sing_box import SING_BOX, SING_BOX_TABLE
from orbyt_tests.services.targets import fetched, own_ipv6, udp_answer
from orbyt_tests.services.vpn import WG_PORT, WireGuard

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "network/transparent-proxy"
# The proxy's model as the image installs it: a template.
TEMPLATE_DIR = "/rom/etc/orbyt-proxy"
TEMPLATE = f"{TEMPLATE_DIR}/proxy.toml"
# The requirement on the backend's configuration, and on sing-box's TUN.
CONFIGURATION = "Configuration from the proxy's model"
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
    online.router.uci(f"set network.wg0.listen_port='{MOVED_PORT}'", "network")
    with WireGuard.connect(online, (), router_dials=True) as tunnel:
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
    # The proxy's page's Stop button, then its Start at boot switch.
    assert page_answer(router, LUCI_ORBYT_PROXY, "stop") == {"ok": True}
    assert page_answer(router, LUCI_ORBYT_PROXY, "disable") == {"ok": True}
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
        assert fetched(router, target)["address"] == online.wan_address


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
