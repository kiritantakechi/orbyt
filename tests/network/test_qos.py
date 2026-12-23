"""network/qos: qosify shapes WAN egress with cake, by host and class.

The fairness test sets the upload rate to 20 Mbit/s, and the ingress
shaping test the download rate to 10 Mbit/s, which the emulator can
saturate, so their results do not depend on the host's speed (design
D11).
"""

import json
import re
import subprocess
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.router import NULL_SESSION
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import DIRECT_TARGET, IPERF_PORTS, WAN_DEVICE
from orbyt_tests.services import qos
from orbyt_tests.services.hooks import WAN, hooks

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

CAPABILITY = "network/qos"
DEFAULT_RATE = "100Mbit"
FAIR_MBIT = 20
FAIR_RATE = f"{FAIR_MBIT}mbit"
# The share of the shaped rate two uploads it limits reach together:
# below it goes cake's overhead (46 bytes a packet) and TCP's back-off,
# above it iperf's own count of the bytes it sent. Measured 2026-11-17:
# 92 % at 20 Mbit, while shaped at 900 Mbit the emulator carried them at
# 92 Mbit.
SHAPED_SHARE = (0.8, 1.05)
FAIR_SECONDS = 60
FAIRNESS = 0.2
VOICE_PORT = 3478  # STUN, a voice rule of /etc/qosify/50-orbyt.conf
# The datagrams a test sends to the voice port, as one flow.
VOICE_SENT = 20
RECOVERY = 60
# How long rpcd's list of the services may take. It runs each of some 50
# init scripts twice, one after the other, 21 s in all on an emulator
# with nothing else to do; ubus waits 30 s by itself, which the R6S's
# passed on a slow runner (run 51227339648).
SERVICES_LIMIT = 120
# Ingress shaping: the interface's ifb, the rate, and how long the
# download runs.
IFB = f"ifb-{WAN_DEVICE}"
DOWN_RATE = 10_000_000
DOWN_SECONDS = 10
# The share of the shaped rate a download it limits reaches: below it
# goes cake's overhead and TCP's back-off, above it iperf's own count.
DOWN_SHARE = (0.8, 1.2)
# A device with a 14-character name, a VLAN of the LAN bridge (busybox's
# ip makes VLANs, not veth pairs), and the ifb its ingress shaping gets:
# "ifb-", the name's first two characters and its last nine.
LONG_DEVICE = "fourteen-chars"
# qosify's page: the status command it runs, and the stylesheets that
# color its classes, its own and the image's theme's.
STATUS_COMMAND = "/usr/sbin/qosify-status"
QOSIFY_CSS = "/luci-static/resources/view/qosify/qosify.css"
THEME_CSS = "/luci-static/corona/cascade.css"
# A rule's selector and body, and a custom property's declaration: the
# body's last one has no semicolon once LuCI's build has minified it.
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
PROPERTY = re.compile(r"(--[\w-]+)\s*:\s*([^;]+)")
CLASS_COLOR = "--qos-c-"
# How many colors the page names for its classes.
CLASS_COLORS = 13
# The theme's selectors for the page's colors, light and dark, and its
# own tokens for either mode.
THEME_MODES = frozendict(
    {
        "light": (":root #qos-app", ":root"),
        "dark": (':root[data-darkmode="true"] #qos-app', ':root[data-darkmode="true"]'),
    }
)
LONG_VLAN = 4001
LONG_IFB = f"ifb-{LONG_DEVICE[:2]}{LONG_DEVICE[-9:]}"


def _cake(router: Router, device: str = WAN_DEVICE) -> str:
    return router.run(f"tc -s qdisc show dev {device} root")


def _sent_bytes(router: Router, device: str) -> int:
    """Return the bytes the root qdisc of ``device`` has sent."""
    (sent,) = re.findall(r"Sent (\d+) bytes", _cake(router, device))
    return int(sent)


def _device_status(router: Router, name: str) -> dict[str, object]:
    """Return qosify's status of the device section ``name``."""
    devices = json.loads(router.run("ubus call qosify status"))["devices"]
    return cast("dict[str, object]", devices.get(name, {}))


def _ifbs(router: Router) -> list[str]:
    return router.run("ls /sys/class/net | grep '^ifb' || true").split()


def _set_wan(router: Router, options: dict[str, str]) -> None:
    """Set (or, given "", delete) qosify's wan options; reload it."""
    commands = [
        f"uci set qosify.wan.{name}={value}"
        if value
        else f"uci -q delete qosify.wan.{name}"
        for name, value in options.items()
    ]
    router.run(
        " ; ".join([*commands, "uci commit qosify", "/etc/init.d/qosify reload"])
    )


@contextmanager
def _ingress_shaped(router: Router, rate: int) -> Generator[None]:
    """Shape pppoe-wan's ingress with cake at ``rate`` bit/s."""
    options = ("ingress", "bandwidth_down")
    previous = {
        name: router.run(f"uci -q get qosify.wan.{name} || true").strip()
        for name in options
    }
    _set_wan(router, {"ingress": "1", "bandwidth_down": f"{rate // 1_000_000}mbit"})
    try:
        shown = f"bandwidth {rate // 1_000_000}Mbit"
        until(
            lambda: shown in (router.try_run(f"tc qdisc show dev {IFB} root") or ""),
            timeout=RECOVERY,
            what=f"cake on {IFB}",
        )
        yield
    finally:
        _set_wan(router, previous)


def _shape(router: Router, rate: str) -> None:
    router.run(f"uci set qosify.wan.bandwidth_up={rate} && uci commit qosify")
    router.run("/etc/init.d/qosify reload")
    shown = rate.replace("mbit", "Mbit")
    until(
        lambda: f"bandwidth {shown}" in _cake(router),
        timeout=RECOVERY,
        what=f"cake at {rate}",
    )


@pytest.fixture
def fair_rate(online: Online) -> Iterator[Online]:
    """Shape at FAIR_RATE for the test."""
    _shape(online.router, FAIR_RATE)
    yield online
    _shape(online.router, DEFAULT_RATE.lower())


@spec(CAPABILITY, "Shape upload only", "Inspect queueing disciplines")
def test_cake_shapes_upload_only(online: Online) -> None:
    router = online.router
    assert re.search(rf"qdisc cake \S+ root .*bandwidth {DEFAULT_RATE}", _cake(router))
    assert "overhead 46" in _cake(router)
    assert _ifbs(router) == []
    assert router.run(f"tc qdisc show dev {WAN_DEVICE} ingress").count("cake") == 0


@spec(
    CAPABILITY, "Fair sharing across internal hosts", "Two hosts upload at full speed"
)
def test_two_hosts_share_the_upload(fair_rate: Online) -> None:
    uploads = [
        fair_rate.client(name).spawn(
            *("iperf3", "--client", DIRECT_TARGET[0], "--port", str(port)),
            *("--time", str(FAIR_SECONDS), "--json"),
            stdout=subprocess.PIPE,
        )
        for name, port in zip(("client-a", "client-b"), IPERF_PORTS, strict=True)
    ]
    rates = [
        json.loads(upload.communicate(timeout=FAIR_SECONDS * 3)[0])["end"]["sum_sent"][
            "bits_per_second"
        ]
        for upload in uploads
    ]
    assert abs(rates[0] - rates[1]) <= FAIRNESS * max(rates), rates
    # The shaper is what limited them: together they ran at its rate,
    # which the emulator carries several times over. Slower, something
    # else held them back.
    low, high = SHAPED_SHARE
    assert low * FAIR_MBIT * 1e6 <= sum(rates) <= high * FAIR_MBIT * 1e6, rates


@spec(CAPABILITY, "DSCP classification", "Classify into the voice tin")
def test_voice_rule_reaches_the_voice_tin(online: Online) -> None:
    before = qos.voice_packets(online.router)
    online.client().probe(
        "send", DIRECT_TARGET[0], "--port", str(VOICE_PORT), "--count", str(VOICE_SENT)
    )
    assert qos.voice_packets(online.router) >= before + VOICE_SENT


@spec(CAPABILITY, "DSCP classification", "Classify by DNS name")
def test_dns_rule_reaches_the_voice_tin(internet_zone: Online) -> None:
    router = internet_zone.router
    with qos.rules(router, f"dns:{qos.VOICE_NAMES}\tvoice"):
        # Each family's answer, from a reply of its own: qosify learnt
        # the address from the reply on pppoe-wan, which has no
        # link-layer header.
        for kind, family, target in (
            ("A", "ipv4", DIRECT_TARGET[0]),
            ("AAAA", "ipv6", DIRECT_TARGET[1]),
        ):
            before = qos.voice_packets(router)
            address = qos.send_by_name(internet_zone, VOICE_SENT, kind)
            assert address == target
            assert address in qos.learnt(router).get(family, []), family
            assert qos.voice_packets(router) >= before + VOICE_SENT, family


@spec(CAPABILITY, "Ingress shaping when configured", "Enable ingress shaping")
def test_ingress_shaping_takes_the_download(online: Online) -> None:
    router = online.router
    with _ingress_shaped(router, DOWN_RATE):
        before = _sent_bytes(router, IFB)
        download = online.client().run(
            *("iperf3", "--client", DIRECT_TARGET[0], "--port", str(IPERF_PORTS[0])),
            *("--reverse", "--time", str(DOWN_SECONDS), "--json"),
            timeout=DOWN_SECONDS * 3,
        )
        received = json.loads(download)["end"]["sum_received"]
        # Every byte of the download went through cake on the ifb,
        # headers on top.
        assert _sent_bytes(router, IFB) - before >= received["bytes"]
        low, high = DOWN_SHARE
        rate = received["bits_per_second"]
        assert low * DOWN_RATE <= rate <= high * DOWN_RATE, rate
    assert _ifbs(router) == []


@spec(
    CAPABILITY,
    "Configured whenever the daemon comes up",
    "A boot with no configuration change",
)
def test_a_boot_shapes_the_upload(online: Online) -> None:
    online.reboot()
    # The datapath's wait is qosify's classifier on pppoe-wan, which
    # only a configured qosify attaches.
    assert re.search(
        rf"qdisc cake \S+ root .*bandwidth {DEFAULT_RATE}", _cake(online.router)
    )


@spec(
    CAPABILITY,
    "Configured whenever the daemon comes up",
    "The daemon exits and comes back",
)
def test_a_respawned_daemon_shapes_the_upload_again(online: Online) -> None:
    router = online.router
    killed = router.run("pidof qosify")
    router.run(f"kill -KILL {killed}")
    # Its classifier goes with it; the daemon procd starts again has
    # none until it is configured.
    until(
        lambda: router.run("pidof qosify || true") not in {"", killed},
        timeout=RECOVERY,
        what="qosify started again",
    )
    online.wait_datapath()
    assert online.recovery <= RECOVERY
    assert re.search(rf"qdisc cake \S+ root .*bandwidth {DEFAULT_RATE}", _cake(router))


@spec(
    CAPABILITY,
    "Configured whenever the daemon comes up",
    "A status query",
)
def test_a_status_query_leaves_the_daemon_alone(online: Online) -> None:
    router = online.router
    log = scratch("qosify-invokes")
    # Every call on qosify's object, from the status queries on: the
    # running action, and rpcd's list of the services, which LuCI's
    # Startup page shows. Its own status call last, which shows the
    # monitor saw them.
    router.run(f"ubus monitor -m invoke >{log} 2>&1 & echo $! >{log}.pid")
    try:
        until(
            lambda: router.run(f"ubus call qosify status >/dev/null; cat {log}"),
            timeout=RECOVERY,
            what="ubus's monitor",
        )
        # rpcd's list runs every init script's running action: by its
        # end, what the first query set off has come.
        router.run("/etc/init.d/qosify running")
        router.run(
            f"ubus -t {SERVICES_LIMIT} call rc list >/dev/null",
            timeout=SERVICES_LIMIT + RECOVERY,
        )
        router.run("ubus call qosify get_stats >/dev/null")

        def recorded() -> str | None:
            shown = router.run(f"cat {log}")
            return shown if "get_stats" in shown else None

        invokes = until(
            recorded,
            timeout=RECOVERY,
            what="the monitor's record of the status queries",
        )
    finally:
        router.run(f"kill $(cat {log}.pid); rm -f {log} {log}.pid")
    assert '"method":"config"' not in invokes, invokes


def _headers(status: str) -> list[str]:
    """Return what qosify-status says of each interface and device."""
    return [str(line) for line in re.findall(r"^===== .* =====$", status, re.MULTILINE)]


@spec(CAPABILITY, "QoS in the web interface", "The QoS page")
def test_the_qos_page_s_sources_show_the_wan_shaped(online: Online) -> None:
    router = online.router
    session = router.luci_session()
    status, executed = router.ubus(session, "file", "exec", {"command": STATUS_COMMAND})
    assert (status, executed.get("code")) == (0, 0), executed
    shown = str(executed["stdout"])
    assert re.search(
        rf"egress status:\nqdisc cake \S+ root .*bandwidth {DEFAULT_RATE}", shown
    ), shown
    assert _headers(shown) == _headers(router.run(STATUS_COMMAND))
    status, daemon = router.ubus(session, "qosify", "status")
    assert status == 0
    assert daemon.keys() == json.loads(router.run("ubus call qosify status")).keys()
    # The page's sources take a logged-in session.
    assert router.ubus(NULL_SESSION, "qosify", "status")[0] != 0


def _rules(css: str) -> dict[str, dict[str, str]]:
    """Return a stylesheet's custom properties, by the rule's selector.

    A selector's rules are merged in order.
    """
    text = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    found: dict[str, dict[str, str]] = {}
    for selector, body in RULE.findall(text):
        found.setdefault(" ".join(selector.split()), {}).update(
            (name, value.strip()) for name, value in PROPERTY.findall(body)
        )
    return found


def _resolved(value: str, tokens: dict[str, str]) -> str:
    """Return ``value`` with a var() of the theme's tokens resolved."""
    named = re.fullmatch(r"var\((--[\w-]+)\)", value)
    return tokens[named[1]].lower() if named else value.lower()


@spec(CAPABILITY, "QoS in the web interface", "Classes told apart")
def test_each_qos_class_has_a_color_of_its_own(online: Online) -> None:
    router = online.router
    qosify = _rules(router.http(QOSIFY_CSS)[1])
    theme = _rules(router.http(THEME_CSS)[1])
    # The page sets its class colors on #qos-app alone, which the
    # theme's selectors outweigh.
    setting = {
        selector
        for selector, properties in qosify.items()
        if any(name.startswith(CLASS_COLOR) for name in properties)
    }
    assert setting == {"#qos-app"}
    classes = {name for name in qosify["#qos-app"] if name.startswith(CLASS_COLOR)}
    assert len(classes) == CLASS_COLORS
    light = theme[":root"]
    for mode, (selector, root) in THEME_MODES.items():
        tokens = {**light, **theme[root]}
        given = {
            name: _resolved(value, tokens)
            for name, value in theme[selector].items()
            if name.startswith(CLASS_COLOR)
        }
        assert given.keys() == classes, mode
        assert len(set(given.values())) == len(given), (mode, given)


@spec(CAPABILITY, "Recovery after redial", "PPPoE redial")
def test_shaping_returns_after_a_redial(online: Online) -> None:
    online.redial()
    # Online waits for qosify's classifier on the new pppoe-wan, and
    # times it.
    assert online.recovery <= RECOVERY
    assert hooks(online.router, WAN_DEVICE) == WAN
    assert "qdisc cake" in _cake(online.router)


@spec(
    CAPABILITY,
    "Ingress shaping when configured",
    "Ingress shaping on a device with a long name",
)
def test_ingress_shaping_names_a_long_device_s_ifb(online: Online) -> None:
    router = online.router
    section = "qosify.long_device"
    router.run(
        f"ip link add link br-lan name {LONG_DEVICE} type vlan id {LONG_VLAN}"
        f" && ip link set {LONG_DEVICE} up"
        f" && uci set {section}=device && uci set {section}.name={LONG_DEVICE}"
        f" && uci set {section}.bandwidth=10mbit && uci set {section}.ingress=1"
        " && uci commit qosify && /etc/init.d/qosify reload"
    )
    try:
        ifb = until(
            lambda: _device_status(router, LONG_DEVICE).get("ifb"),
            timeout=RECOVERY,
            what=f"qosify's ifb for {LONG_DEVICE}",
        )
        assert ifb == LONG_IFB
        assert "qdisc cake" in router.run(f"tc qdisc show dev {LONG_IFB} root")
    finally:
        router.run(
            f"uci -q delete {section}; uci commit qosify; /etc/init.d/qosify reload;"
            f" ip link del {LONG_DEVICE}"
        )
    assert _ifbs(router) == []
