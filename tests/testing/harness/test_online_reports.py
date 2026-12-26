"""testing/harness: what a failure with the router online leaves."""

import re
import shlex
import subprocess
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING, Literal, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.fixtures import claim
from orbyt_tests.device.shell import SSH_PORT
from orbyt_tests.sandbox.topology import LAN_PREFIX
from orbyt_tests.services.fixtures import pytest_runtest_makereport
from orbyt_tests.services.report import DNSMASQ_WAITS
from orbyt_tests.services.vpn import WireGuard

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

CAPABILITY = "testing/harness"
# One part of a report's section: its heading, then its text.
SECTION = re.compile(r"(?ms)^--- (.+?)\n(.*?)(?=^--- |\Z)")


def _report(
    item: pytest.Item,
    outcome: Literal["passed", "failed"],
    when: Literal["setup", "call", "teardown"] = "call",
) -> pytest.TestReport:
    """Return what the services layer's report hook makes of a report.

    The report is on ``item``, whose module is online.
    """
    report = pytest.TestReport("demo", ("demo", 0, "demo"), {}, outcome, None, when)
    call = pytest.CallInfo.from_call(lambda: None, when)
    hook = pytest_runtest_makereport(item, call)
    next(hook)
    try:
        hook.send(report)
    except StopIteration as stopped:
        return cast("pytest.TestReport", stopped.value)
    msg = "the report hook did not return a report"
    raise AssertionError(msg)


@spec(
    CAPABILITY,
    "A failing test shows the router's state",
    "A failing test with the router online",
)
def test_a_failing_online_test_names_the_datapath(
    online: Online, request: pytest.FixtureRequest
) -> None:
    sections = dict(_report(request.node, "failed").sections)
    parts = dict(SECTION.findall(sections["datapath"]))
    assert "default via " in parts["client-a$ ip -6 route"]
    assert '"up": true' in parts["router$ ifstatus wan"]
    assert "/usr/sbin/dnsmasq" in parts[f"router$ {DNSMASQ_WAITS}"]
    assert online.session.interface in parts["ISP sessions"]
    assert parts["ISP pppd log"].strip()
    setup = dict(_report(request.node, "failed", "setup").sections)
    assert setup.keys() == sections.keys()
    assert _report(request.node, "passed").sections == []


# A table of the test's own on the router, which drops new connections
# to SSH: the router takes none, while the one open goes on
# (test-fidelity D14).
NO_NEW_SSH = "orbyt_test_no_new_ssh"
REPORT_SECONDS = 20.0


@spec(
    CAPABILITY,
    "A failing test shows the router's state",
    "A failing test with the router unreachable",
)
def test_a_report_of_an_unreachable_router_is_quick(
    online: Online, request: pytest.FixtureRequest
) -> None:
    router = online.router
    hook = "{ type filter hook input priority -10; }"
    router.run(
        f"nft add table inet {NO_NEW_SSH}"
        f" && nft add chain inet {NO_NEW_SSH} input {shlex.quote(hook)}"
        f" && nft add rule inet {NO_NEW_SSH} input tcp dport {SSH_PORT}"
        " ct state new drop"
    )
    try:
        started = time.monotonic()
        sections = dict(_report(request.node, "failed").sections)
        took = time.monotonic() - started
    finally:
        router.run(f"nft delete table inet {NO_NEW_SSH}")
    parts = dict(SECTION.findall(sections["datapath"]))
    assert parts["router"].startswith("(no new connection within")
    assert "default via " in parts["client-a$ ip -6 route"]
    assert online.session.interface in parts["ISP sessions"]
    assert took < REPORT_SECONDS


@spec(CAPABILITY, "What a test sets up, it takes down", "A setup that fails halfway")
def test_a_setup_that_fails_halfway_leaves_no_tunnel(online: Online) -> None:
    peer = online.network["wg-peer"]
    # A route the peer refuses, after its tunnel exists.
    with (
        pytest.raises(subprocess.CalledProcessError, match="no-such-route"),
        WireGuard.connect(online, ["no-such-route"]),
    ):
        pass
    assert peer.run("ip", "-o", "link", "show", "type", "wireguard") == ""
    with WireGuard.connect(online, [LAN_PREFIX]):
        pass
    assert peer.run("ip", "-o", "link", "show", "type", "wireguard") == ""


@spec(
    CAPABILITY,
    "No reset of a router a module keeps",
    "A test that would reset a module's router",
)
def test_a_reset_of_a_module_s_router_is_refused() -> None:
    held = cast("Router", SimpleNamespace(holder="testing.test_demo"))
    with pytest.raises(
        pytest.fail.Exception, match=re.escape("testing.test_demo keeps the router")
    ):
        claim(held)
    claim(cast("Router", SimpleNamespace(holder=None)))
