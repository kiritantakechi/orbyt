"""firmware/health-check: what makes a boot healthy.

Settings kept on a disk, the LAN with its firewall, DNS, SSH and the web
interface, and every registered check make a healthy boot.
"""

import json
import re
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast

from orbyt_tests import spec
from orbyt_tests.device.ab import getenv, other, setenv, slot, status
from orbyt_tests.device.firewall import ruleset_refused
from orbyt_tests.device.modules import marked, module_requests
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import HEALTH_CHECKS, HEALTH_RESULT, health_check, scratch
from orbyt_tests.device.procd import triggers_held
from orbyt_tests.device.router import BOOT_ID
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import WAN_DEVICE
from orbyt_tests.services.proxy import BACKENDS, LISTED_MODEL, proxy_start

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from orbyt_tests.device.router import Router

CAPABILITY = "firmware/health-check"
FAILING = scratch("demo-fails")
# Limits short enough for a test and long enough for a check that fails
# at once to fail twice. A test sets them without committing them: they
# hold for the health check it runs, which reads the changes in
# /tmp/.uci, and the boot it reboots into checks with the image's
# limits. How long one check may take is the image's limit here too.
QUICK_LIMITS = frozendict({"total": 6, "interval": 3})
# Limits long enough for a check to fail for a few rounds and then
# pass: a service that comes up late, a clock set forward, a switch
# written meanwhile, or a router that is slow while its WAN, without a
# provider, dials again every 40 s. A healthy router ends the check at
# the first round that passes.
SLOW_LIMITS = frozendict({"total": 60, "interval": 3})
DAY = 86400
# A directory ahead of the system's on PATH, holding a U-Boot tool that
# fails.
BROKEN = scratch("broken-tools")
# A service that comes up late: its check records each run, and passes
# once the service's mark exists.
LATE_RUNS = scratch("late-runs")
LATE_UP = scratch("late-up")
# Each run of a check that fails until FAILING goes.
DEMO_RUNS = scratch("demo-runs")
# The boots in which a check failed, on the overlay, which a reboot
# keeps.
FAILURES = "/root/demo-failures"
# Ports an administrator's configuration moves the web interface to.
MOVED_WEB = frozendict({"listen_http": 20080, "listen_https": 20443})
# Every registered check, as the health check runs them, whatever each
# answers.
EVERY_CHECK = f'for check in {HEALTH_CHECKS}/*; do "$check" || :; done'
# Each backend's test of its datapath, one of which the release sync
# waits on (orbyt_proxy_holds), whatever it answers.
EVERY_DATAPATH = "; ".join(
    f"{backend.service} holds || :" for backend in BACKENDS.values()
)
# What the kernel's request for a device's module names: netdev-<name>.
DEVICE_MODULE = "netdev-"
# How long a server that was told to stop may still listen.
CLOSED_TIMEOUT = 30
# The overlay in memory that mount_root gives a router whose disk takes
# none, at the place of the root in use.
OVERLAY_IN_MEMORY = (
    "mkdir -p /tmp/root/upper /tmp/root/work && mount -t overlay"
    " -o lowerdir=/,upperdir=/tmp/root/upper,workdir=/tmp/root/work"
    " overlayfs:/tmp/root /"
)
WAN_GONE_TIMEOUT = 30
# Command markers for module-request tracing: daemons restarted when
# the WAN goes down also request its device, so markers isolate the
# health checks from background activity.
CHECKS = "checks"
SURELY_ASKS = "surely-asks"


def _set_limits(limits: Mapping[str, int]) -> str:
    """Return the commands that set the health check's ``limits``."""
    return " && ".join(
        f"uci set orbyt-ab.healthcheck.{name}={value}" for name, value in limits.items()
    )


def _check(
    router: Router, limits: Mapping[str, int], *, broken: str | None = None
) -> dict[str, object]:
    """Run the health check with ``limits``; return what it recorded.

    With ``broken``, that U-Boot tool fails for the health check at
    once, before it reads anything it is given.
    """
    path = ""
    if broken is not None:
        router.run(
            f"mkdir -p {BROKEN} && printf '#!/bin/sh\\nexit 1\\n' >{BROKEN}/{broken}"
            f" && chmod +x {BROKEN}/{broken}"
        )
        path = f"PATH={BROKEN}:$PATH "
    router.run(f"{_set_limits(limits)} && {path}orbyt-healthcheck", timeout=120)
    return cast("dict[str, object]", json.loads(router.run(f"cat {HEALTH_RESULT}")))


def _wait_closed(router: Router, *ports: int) -> None:
    """Wait until nothing listens on the TCP ``ports`` any more."""
    listed = " or ".join(f"sport = :{port}" for port in ports)
    until(
        lambda: router.run(f"ss -Hltn '( {listed} )'") == "",
        what=f"ports {ports} closed",
        timeout=CLOSED_TIMEOUT,
    )


@contextmanager
def _stopped(router: Router, service: str, *ports: int) -> Generator[None]:
    """Keep ``service`` stopped inside the block.

    Its TCP ``ports`` are closed there. With a stopped service procd
    forgets its triggers, but not the commands they queued: a reload
    that an interface asked for before the stop would start the service
    again.
    """
    with triggers_held(router):
        router.run(f"/etc/init.d/{service} stop")
        _wait_closed(router, *ports)
        yield


def _register(router: Router, name: str, body: str) -> None:
    """Install a registered check."""
    router.run(
        f"printf '#!/bin/sh\\n%s\\n' '{body}' > {health_check(name)}"
        f" && chmod +x {health_check(name)}"
    )


@spec(CAPABILITY, "Built-in checks", "WAN down, everything else healthy")
def test_wan_is_not_a_criterion(router: Router) -> None:
    router.run("ifdown wan")
    assert json.loads(router.run("ifstatus wan"))["up"] is False
    result = _check(router, SLOW_LIMITS)
    assert (result["result"], result["failed"]) == ("pass", [])


@spec(CAPABILITY, "Built-in checks", "The proxy on without a WAN")
def test_a_proxy_without_the_wan_passes(router: Router) -> None:
    router.run("ifdown wan")
    proxy_start(router, LISTED_MODEL)
    result = _check(router, SLOW_LIMITS)
    assert (result["result"], result["failed"]) == ("pass", [])


@spec(CAPABILITY, "Built-in checks", "Web server not up")
def test_web_server_down_fails(router: Router) -> None:
    with _stopped(router, "uhttpd", 80, 443):
        result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["web"])


@spec(CAPABILITY, "Built-in checks", "Web server on ports of its configuration")
def test_web_server_on_moved_ports_passes(router: Router) -> None:
    moves = " && ".join(
        f"uci delete uhttpd.main.{option}"
        f" && uci add_list uhttpd.main.{option}='0.0.0.0:{port}'"
        f" && uci add_list uhttpd.main.{option}='[::]:{port}'"
        for option, port in MOVED_WEB.items()
    )
    router.run(f"{moves} && uci commit uhttpd && /etc/init.d/uhttpd restart")
    # Nothing listens on port 80 any more: the web server serves the LAN
    # on the ports its configuration names.
    _wait_closed(router, 80)
    result = _check(router, SLOW_LIMITS)
    assert (result["result"], result["failed"]) == ("pass", [])


@spec(CAPABILITY, "Built-in checks", "DNS server not up")
def test_dns_server_down_fails(router: Router) -> None:
    with _stopped(router, "dnsmasq", 53):
        result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["dns"])


@spec(CAPABILITY, "Built-in checks", "Firewall not loaded")
def test_a_firewall_not_loaded_fails(router: Router) -> None:
    router.run("nft delete table inet fw4")
    result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["firewall"])


@spec(CAPABILITY, "Built-in checks", "Firewall on its fallback")
def test_a_firewall_on_its_fallback_fails(router: Router) -> None:
    with ruleset_refused(router):
        result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["firewall"])


@spec(CAPABILITY, "Built-in checks", "Settings kept in memory")
def test_settings_kept_in_memory_fail(router: Router) -> None:
    # The disk's filesystem stays at /overlay all the same.
    router.run(OVERLAY_IN_MEMORY)
    result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["overlay"])


@spec(CAPABILITY, "Built-in checks", "Services turned off")
def test_services_turned_off_pass(router: Router) -> None:
    router.run("/etc/init.d/dnsmasq disable")
    router.uci("set uhttpd.main.enabled=0", "uhttpd")
    with _stopped(router, "dnsmasq", 53):
        router.run("/etc/init.d/uhttpd restart")
        _wait_closed(router, 80)
        result = _check(router, SLOW_LIMITS)
    assert (result["result"], result["failed"]) == ("pass", [])


@spec(CAPABILITY, "Components can register checks", "Registered check fails")
def test_failing_registered_check(router: Router) -> None:
    _register(router, "demo", "exit 1")
    result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["demo"])


@spec(CAPABILITY, "Components can register checks", "Check times out")
def test_slow_registered_check(router: Router) -> None:
    _register(router, "slow", "sleep 600")
    result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["slow"])


@spec(
    CAPABILITY,
    "A result handled by the trial boot state",
    "Check passes during trial boot",
)
def test_pass_confirms_the_slot(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=2)
    result = _check(router, SLOW_LIMITS)
    assert (result["result"], result["failed"]) == ("pass", [])
    assert (getenv(router, "upgrade_available"), getenv(router, "bootcount")) == (
        "0",
        "0",
    )
    router.reboot()
    assert slot(router) == running


@spec(
    CAPABILITY,
    "A result handled by the trial boot state",
    "Check fails during trial boot",
)
def test_trial_failure_reboots(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    # Fails for this boot only: /tmp starts empty, so the next boot
    # passes and confirms. Each failure leaves its boot behind on the
    # overlay, which the reboot keeps.
    router.run(f"touch {FAILING}")
    _register(
        router,
        "demo",
        f"[ ! -e {FAILING} ] || {{ cat {BOOT_ID} >>{FAILURES}; exit 1; }}",
    )
    previous_boot = router.boot_id()
    router.detach(f"{_set_limits(QUICK_LIMITS)} && orbyt-healthcheck")
    router.wait_rebooted(previous_boot)
    # The check failed in the boot that rebooted, as often as the limits
    # let it try, and in no other; the slot on trial boots again.
    assert set(router.run(f"cat {FAILURES}").split()) == {previous_boot}
    assert slot(router) == running
    confirmed = f"slot {running} passed its trial boot and is confirmed"
    router.wait_logged(confirmed, by="orbyt-healthcheck", timeout=300, every=2)


@spec(CAPABILITY, "The trial watchdog starts first", "The image's boot scripts")
def test_the_trial_watchdog_is_the_first_boot_script(router: Router) -> None:
    scripts = router.run("ls /etc/rc.d | grep '^S'").split()
    assert scripts[0] == "S00orbyt-trial", scripts


@spec(
    CAPABILITY,
    "The trial watchdog starts first",
    "A service that starts after the health check",
)
def test_a_service_up_after_the_check_began_passes(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    _register(router, "late", f"echo ran >>{LATE_RUNS}; [ -e {LATE_UP} ]")
    router.detach(f"{_set_limits(SLOW_LIMITS)} && orbyt-healthcheck")
    # The service comes up once the health check has found it down.
    until(
        lambda: router.try_run(f"cat {LATE_RUNS}"),
        timeout=SLOW_LIMITS["total"],
        what="the health check's first run of the late check",
    )
    router.run(f"touch {LATE_UP}")
    confirmed = f"slot {running} passed its trial boot and is confirmed"
    router.wait_logged(confirmed, by="orbyt-healthcheck", timeout=SLOW_LIMITS["total"])
    # It ran once at least with the service down, then once with it up.
    assert len(router.run(f"cat {LATE_RUNS}").split()) > 1
    assert getenv(router, "upgrade_available") == "0"


@spec(CAPABILITY, "Time limits on a steady clock", "Clock set during a trial boot")
def test_a_clock_set_forward_does_not_end_a_trial(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    router.run(f"touch {FAILING}")
    _register(router, "demo", f"echo run >>{DEMO_RUNS}; [ ! -e {FAILING} ]")
    previous_boot = router.boot_id()
    router.detach(f"{_set_limits(SLOW_LIMITS)} && orbyt-healthcheck")
    until(
        lambda: (
            router.returncode("pgrep -f /usr/sbin/orbyt-healthcheck >/dev/null") == 0
        ),
        timeout=30,
        what="the health check running",
    )
    # A day forward, as NTP sets a clock that lagged, while the check
    # still fails for two more rounds; then it passes, well within the
    # total time limit.
    router.run(f"date -s @$(($(date +%s) + {DAY})) >/dev/null")
    failed = len((router.try_run(f"cat {DEMO_RUNS}") or "").split())
    until(
        lambda: len((router.try_run(f"cat {DEMO_RUNS}") or "").split()) >= failed + 2,
        timeout=SLOW_LIMITS["total"],
        what="two more failing rounds of the check",
    )
    router.run(f"rm {FAILING}")
    confirmed = f"slot {running} passed its trial boot and is confirmed"
    router.wait_logged(confirmed, by="orbyt-healthcheck", timeout=SLOW_LIMITS["total"])
    assert router.boot_id() == previous_boot


@spec(
    CAPABILITY,
    "Only the slot the checks began on confirmed",
    "A switch written during the checks",
)
def test_a_switch_written_during_the_checks_stays(router: Router) -> None:
    running = slot(router)
    inactive = other(running)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    router.run(f"touch {FAILING}")
    _register(router, "demo", f"[ ! -e {FAILING} ]")
    previous_boot = router.boot_id()
    router.detach(f"{_set_limits(SLOW_LIMITS)} && orbyt-healthcheck")
    until(
        lambda: (
            router.returncode("pgrep -f /usr/sbin/orbyt-healthcheck >/dev/null") == 0
        ),
        timeout=30,
        what="the health check running",
    )
    # The other slot made the trial slot, as orbyt-slot switch writes it
    # before its reboot; then the check passes.
    setenv(router, boot_slot=inactive, upgrade_available=1, bootcount=0)
    router.run(f"rm {FAILING}")
    left = f"left the switch to slot {inactive} in place"
    router.wait_logged(left, by="orbyt-healthcheck", timeout=SLOW_LIMITS["total"])
    assert (getenv(router, "boot_slot"), getenv(router, "upgrade_available")) == (
        inactive,
        "1",
    )
    assert not router.has_logged("is confirmed", by="orbyt-healthcheck")
    assert router.boot_id() == previous_boot


@spec(
    CAPABILITY,
    "A result handled by the trial boot state",
    "Check fails on a confirmed system",
)
def test_confirmed_failure_only_records(router: Router) -> None:
    assert getenv(router, "upgrade_available") in {None, "0"}
    _register(router, "demo", "exit 1")
    previous_boot = router.boot_id()
    result = _check(router, QUICK_LIMITS)
    assert (result["result"], result["failed"]) == ("fail", ["demo"])
    assert router.boot_id() == previous_boot
    assert router.has_logged("is unhealthy: demo", by="orbyt-healthcheck")


@spec(
    CAPABILITY,
    "No reboot for an environment out of reach",
    "Environment that cannot be read",
)
def test_an_environment_that_cannot_be_read_is_a_failure(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    previous_boot = router.boot_id()
    result = _check(router, QUICK_LIMITS, broken="fw_printenv")
    assert (result["result"], result["failed"]) == ("fail", ["environment"])
    assert router.boot_id() == previous_boot
    assert (getenv(router, "upgrade_available"), getenv(router, "bootcount")) == (
        "1",
        "0",
    )


@spec(
    CAPABILITY,
    "No reboot for an environment out of reach",
    "Confirmation that cannot be written",
)
def test_a_confirmation_that_cannot_be_written_is_a_failure(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    previous_boot = router.boot_id()
    result = _check(router, SLOW_LIMITS, broken="fw_setenv")
    assert (result["result"], result["failed"]) == ("fail", ["confirm"])
    assert router.boot_id() == previous_boot
    assert getenv(router, "upgrade_available") == "1"
    assert not router.has_logged("is confirmed", by="orbyt-healthcheck")


@spec(CAPABILITY, "Slot status query", "Query status")
def test_the_slot_status_names_the_slot_and_its_state(router: Router) -> None:
    _register(router, "demo", "exit 1")
    _check(router, QUICK_LIMITS)
    shown = status(router)
    assert shown["slot"] == slot(router)
    assert shown["state"] == "confirmed"
    assert re.fullmatch(
        r"fail at \d{4}-\d\d-\d\d \d\d:\d\d:\d\d \(failed: demo\)", shown["health"]
    )


@spec(CAPABILITY, "Slot status query", "The slot tried first did not boot")
def test_a_slot_that_did_not_boot_is_named(router: Router) -> None:
    # What U-Boot leaves when it falls back from a slot whose kernel
    # does not load: the environment names that slot.
    running = slot(router)
    missing = other(running)
    setenv(router, boot_slot=missing, upgrade_available=0, bootcount=0)
    result = _check(router, SLOW_LIMITS)
    assert (result["result"], result["failed"]) == ("pass", [])
    said = f"slot {missing}, which U-Boot tries first, did not boot"
    assert status(router)["state"] == f"fallback: {said}"
    assert page_answer(router, LUCI_ORBYT, "slots")["state"] == "fallback"
    assert router.has_logged(said, by="orbyt-healthcheck")
    assert getenv(router, "boot_slot") == missing
    # When U-Boot falls back from an unbootable trial slot
    # (upgrade_available=1, boot_slot != running), the fallback slot is
    # not on trial: passing must not confirm or overwrite U-Boot's
    # environment, and a failing check must not reboot.
    setenv(router, boot_slot=missing, upgrade_available=1, bootcount=1)
    healthy = _check(router, SLOW_LIMITS)
    assert (healthy["result"], healthy["failed"]) == ("pass", [])
    assert (
        getenv(router, "boot_slot"),
        getenv(router, "upgrade_available"),
        getenv(router, "bootcount"),
    ) == (missing, "1", "1")
    assert not router.has_logged("is confirmed", by="orbyt-healthcheck")
    previous_boot = router.boot_id()
    _register(router, "demo", "exit 1")
    unhealthy = _check(router, QUICK_LIMITS)
    assert (unhealthy["result"], unhealthy["failed"]) == ("fail", ["demo"])
    assert router.boot_id() == previous_boot
    assert (
        getenv(router, "boot_slot"),
        getenv(router, "upgrade_available"),
        getenv(router, "bootcount"),
    ) == (missing, "1", "1")
    assert router.has_logged("is unhealthy: demo", by="orbyt-healthcheck")


@spec(CAPABILITY, "Checks ask for no module", "The WAN not there")
def test_the_checks_ask_for_no_module_without_the_wan(router: Router) -> None:
    router.run("ifdown wan")
    until(
        lambda: router.returncode(f"[ -e /sys/class/net/{WAN_DEVICE} ]") != 0,
        timeout=WAN_GONE_TIMEOUT,
        what=f"{WAN_DEVICE} gone",
    )
    with module_requests(router) as requested:
        router.run(marked(CHECKS, EVERY_CHECK))
        router.run(marked(CHECKS, EVERY_DATAPATH))
        router.run(marked(SURELY_ASKS, f"ip link show dev {WAN_DEVICE} || :"))
        requests = requested()
    assert any(request.was_asked_by(SURELY_ASKS) for request in requests), requests
    asked = [
        request.arguments
        for request in requests
        if request.was_asked_by(CHECKS) and DEVICE_MODULE in request.arguments
    ]
    assert asked == [], requests
