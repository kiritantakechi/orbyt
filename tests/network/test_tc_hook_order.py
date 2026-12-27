"""network/tc-hook-order: who attaches where and owns which mark bits.

The emulator tests run with the proxy on, so every component holds its
hooks: on pppoe-wan einat first on tcx, then qosify and the WAN programs
of the proxy's backend (proxy.BACKEND), if it has any, in the order
they attached; on br-lan the backend's programs, if any, alone. honk has
programs on both, sing-box on neither.
"""

import json
import re
import subprocess
import time
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import SCRIPTS_DIR
from orbyt_tests.sandbox.netprobe import HTTP_PORT
from orbyt_tests.sandbox.netprobe.server import BIG
from orbyt_tests.sandbox.topology import DIRECT_TARGET, WAN_DEVICE
from orbyt_tests.services import qos
from orbyt_tests.services.hooks import (
    EINAT,
    QOSIFY,
    QOSIFY_CLSACT,
    QOSIFY_SHAPING,
    WAN,
    hooks,
    tc_programs,
    wan_holds,
)
from orbyt_tests.services.proxy import BACKEND, EACH_BACKEND, proxy_pid, wait_proxy

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "network/tc-hook-order"
# The proxy's bypass bit, which honk and sing-box keep for their own
# sockets (config/marks.tsv).
PROXY_BIT = "0x00000100"
# pppoe-wan's components, and when qosify falls back to clsact: einat
# and the backend on tcx, qosify's filters after.
WAN_COMPONENTS = (EINAT, QOSIFY, BACKEND.wan)
FALLBACK = (EINAT, BACKEND.wan, QOSIFY_CLSACT)
SETTLE = 60
# The rate the WAN's ingress is shaped at, which no traffic here nears.
DOWN_RATE = 100_000_000
# Burst size and interval for the ICMP ingress test: dense enough that
# echo replies stand out clearly above low-rate WAN background traffic
# measured over an equal quiet window.
PINGS = 200
PING_INTERVAL = 0.01
# The router's own fetches from the direct target, and the packets each
# sends out at least: its SYN, its request and its FIN.
FETCHES = 30
FETCH_PACKETS = 3


def _filters(router: Router) -> str:
    """Return the legacy tc filters on pppoe-wan, of both directions."""
    shown = (
        f"tc filter show dev {WAN_DEVICE} ingress;"
        f" tc filter show dev {WAN_DEVICE} egress"
    )
    return router.run(shown).strip()


def _is_running_anew(router: Router, process: str, old: str) -> bool:
    """Return whether one ``process`` runs, and not ``old``."""
    pid = router.run(f"pidof {process} || true")
    return pid not in {"", old} and " " not in pid


def _is_in_order(router: Router) -> bool:
    return (
        wan_holds(hooks(router, WAN_DEVICE), *WAN_COMPONENTS)
        and _filters(router) == ""
        and hooks(router, "br-lan") == BACKEND.lan_bridge
    )


def _wait_order(router: Router, what: str) -> None:
    """Wait until the WAN and LAN ports hold their programs in order."""
    until(lambda: _is_in_order(router), timeout=SETTLE, what=what)


def _set_tcx(router: Router, value: str) -> None:
    """Set (or, given "", delete) qosify's tcx option; reload qosify."""
    option = "qosify.@defaults[0].tcx"
    change = f"uci set {option}={value}" if value else f"uci -q delete {option}"
    router.run(f"{change} ; uci commit qosify && /etc/init.d/qosify reload")


def _qosify_runs(router: Router, direction: str) -> int:
    """Return how often qosify's ``direction`` classifier has run.

    The classifier is the one on ``direction`` of pppoe-wan.

    qosify's own counters (ubus get_stats) add up both directions, so
    this reads the run count of the program instance on the hook
    (kernel.bpf_stats_enabled).
    """
    (program,) = [
        found["prog_id"]
        for found in tc_programs(router, WAN_DEVICE)
        if (found["kind"], found["name"]) == (f"tcx/{direction}", "qosify_classify")
    ]
    return int(
        json.loads(router.run(f"bpftool -j prog show id {program}")).get("run_cnt", 0)
    )


@pytest.fixture
def without_tcx(proxy: Online, internet_zone: Online) -> Iterator[Online]:
    """Have qosify attach with clsact, as on a kernel without tcx."""
    del internet_zone  # the names a dns: rule sends to a class resolve to the LAN
    router = proxy.router
    _set_tcx(router, "0")
    try:
        until(
            lambda: wan_holds(hooks(router, WAN_DEVICE), *FALLBACK),
            timeout=SETTLE,
            what="qosify on clsact",
        )
        yield proxy
    finally:
        _set_tcx(router, "")
        _wait_order(router, "qosify on tcx again")


@spec(CAPABILITY, "Programs and order on the WAN port", "Check the WAN port")
def test_wan_port_runs_einat_first(proxy: Online) -> None:
    shown = hooks(proxy.router, WAN_DEVICE)
    assert wan_holds(shown, *WAN_COMPONENTS), shown
    assert _filters(proxy.router) == ""


@spec(CAPABILITY, "Programs and order on the WAN port", "The ingress shaped")
def test_a_shaped_ingress_ends_in_qosify(proxy: Online) -> None:
    router = proxy.router
    # qosify redirects to the ifb, which ends the chain: whatever is
    # attached as a tcx link, now or later, has had the packet by then.
    with qos.ingress_shaped(router, DOWN_RATE):
        shown = hooks(router, WAN_DEVICE)
        assert wan_holds(shown, EINAT, BACKEND.wan, QOSIFY_SHAPING), shown
    _wait_order(router, "qosify's classifiers on tcx again")


@spec(CAPABILITY, "Only the proxy on the LAN port", "Check the LAN port")
def test_lan_port_runs_only_the_proxy(proxy: Online) -> None:
    router = proxy.router
    # The backend's programs alone, on tcx: none of einat's or qosify's,
    # and no legacy tc filter beside them.
    assert hooks(router, "br-lan") == BACKEND.lan_bridge
    shown = "tc filter show dev br-lan ingress; tc filter show dev br-lan egress"
    assert router.run(shown) == ""


@spec(
    CAPABILITY, "Pass-through returns continue the chain", "ICMP reply on WAN ingress"
)
def test_icmp_reply_reaches_qosify_and_the_host(proxy: Online) -> None:
    router = proxy.router
    router.run("sysctl -qw kernel.bpf_stats_enabled=1")
    try:
        before = _qosify_runs(router, "ingress")
        # Measure baseline WAN background classifier runs over a quiet
        # window matching the upcoming ping burst duration.
        time.sleep(PINGS * PING_INTERVAL)
        quiet = _qosify_runs(router, "ingress") - before
        assert quiet < PINGS // 4, f"{quiet} runs without pings: too busy a WAN to tell"
        before += quiet
        pinged = proxy.client().run(
            *("ping", "-q", "-c", str(PINGS), "-i", str(PING_INTERVAL), "-W", "2"),
            DIRECT_TARGET[0],
        )
        received = re.search(r"(\d+) received", pinged)
        assert received is not None, pinged
        replies = int(received[1])
        assert replies > PINGS // 2, pinged
        # One run for each reply at least: the background alone makes
        # far fewer.
        assert _qosify_runs(router, "ingress") - before >= replies
    finally:
        router.run("sysctl -qw kernel.bpf_stats_enabled=0")


@spec(
    CAPABILITY,
    "Pass-through returns continue the chain",
    "The router's direct traffic on WAN egress",
)
def test_the_router_s_direct_traffic_reaches_qosify(proxy: Online) -> None:
    router = proxy.router
    # qosify attaches after the programs already there: started anew, it
    # comes after the backend's.
    old = router.run("pidof qosify || true")
    router.run("/etc/init.d/qosify restart")
    until(
        lambda: _is_running_anew(router, "qosify", old) and _is_in_order(router),
        timeout=SETTLE,
        what="qosify anew, after the backend",
    )
    egress = [*WAN["tcx/egress"]]
    egress[-1:-1] = BACKEND.wan.get("tcx/egress", [])
    assert hooks(router, WAN_DEVICE)["tcx/egress"] == egress
    # qosify gives the direct target's traffic the Voice class, which
    # cake counts: a packet counts only where qosify's classifier ran
    # for it, after the programs before it passed it.
    with qos.rules(router, f"{DIRECT_TARGET[0]}\tvoice"):
        assert hooks(router, WAN_DEVICE)["tcx/egress"] == egress
        before = qos.voice_packets(router)
        fetch = f"uclient-fetch -qO /dev/null http://{DIRECT_TARGET[0]}:{HTTP_PORT}/"
        router.run(f"for i in $(seq {FETCHES}); do {fetch} || exit 1; done")
        assert qos.voice_packets(router) - before >= FETCHES * FETCH_PACKETS


@spec(CAPABILITY, "Pass-through returns continue the chain", "Fragmented UDP reply")
def test_fragmented_reply_arrives_whole(proxy: Online) -> None:
    seen = proxy.client().probe("udp", DIRECT_TARGET[0], "--big")
    assert seen["size"] == BIG
    assert seen["address"] == proxy.wan_address


@spec(CAPABILITY, "Order independent of startup order", "After restarting components")
def test_order_survives_restarts_and_a_redial(proxy: Online) -> None:
    router = proxy.router
    # Each component's daemon: one that is stopping keeps its programs
    # for a moment, so the order counts once the new one runs.
    for daemon in ("qosify", "einat"):
        old = router.run(f"pidof {daemon} || true")
        router.run(f"/etc/init.d/{daemon} restart")
        until(
            lambda daemon=daemon, old=old: _is_running_anew(router, daemon, old),
            timeout=SETTLE,
            what=f"{daemon} running anew",
        )
        _wait_order(router, f"the order after restarting {daemon}")
    old = proxy_pid(router)
    router.run(f"{BACKEND.service} restart")
    wait_proxy(router, replacing=old)
    _wait_order(router, f"the order after restarting {BACKEND.name}")
    proxy.redial()
    _wait_order(router, "the order after a redial")


@spec(CAPABILITY, "Centralized mark bit allocation", "Overlapping mark configured")
def test_overlapping_mark_is_reported(tmp_path: Path) -> None:
    template = tmp_path / "feed" / "net" / "demo" / "files" / "uci-config"
    template.parent.mkdir(parents=True)
    template.write_text(
        f"config demo 'config'\n\toption mark '{PROXY_BIT}'\n", encoding="utf-8"
    )
    result = subprocess.run(
        [SCRIPTS_DIR / "marks.sh", tmp_path / "feed"],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode != 0
    assert (
        f"mark {PROXY_BIT} (demo) overlaps {PROXY_BIT} (orbyt-daemons)" in result.stderr
    )

    template.write_text("config demo 'config'\n", encoding="utf-8")
    result = subprocess.run(
        [SCRIPTS_DIR / "marks.sh", tmp_path / "feed"],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr


@spec(CAPABILITY, "Programs and order on the WAN port", "Kernel without tcx")
def test_qosify_falls_back_to_clsact(without_tcx: Online) -> None:
    router = without_tcx.router
    shown = hooks(router, WAN_DEVICE)
    assert wan_holds(shown, *FALLBACK), shown
    with qos.rules(router, f"dns:{qos.VOICE_NAMES}\tvoice"):
        before = qos.voice_packets(router)
        qos.send_by_name(without_tcx, 20)
        assert qos.voice_packets(router) >= before + 20
