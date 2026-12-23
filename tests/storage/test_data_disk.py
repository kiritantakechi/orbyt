"""storage/data-disk: the USB data disk and its dependents.

The tests cover what waits for the disk and what goes on without it.

The module's data disk is a blank image made the data disk with
``orbyt-data init`` (the ``data_disk`` fixture); the app Pod is declared
on it, so that the container service has something to start. A spare
disk comes and goes for the tests that need a second one. Each test asks
for the state it needs, the disk in (``pod``) or a boot without it
(``without_disk``), and the fixture brings the router there from
whatever state the test before left: the tests without the disk share
one boot while it stays out, and a test with the disk after them has it
plugged back in, as a disk that comes late is. The data disk is pulled
out while the router is off, as a disk is best moved, but in the tests
of a removal in use: what it would lose is written out to it first.

The proxy's state on the disk is its backend's, honk's or sing-box's
(Backend.state): the proxy suite runs those tests once more,
against sing-box (sing-box-backend D9).
"""

import json
import re
import time
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import CRONTAB, HEALTH_RESULT, scratch
from orbyt_tests.device.procd import triggers_held
from orbyt_tests.device.storage import (
    INIT_TIMEOUT,
    MOUNT,
    PLUG_TIMEOUT,
    SUBVOLUMES,
    Disk,
    announce,
    boot_disk_entries,
    device,
    initialize,
    mount_options,
    removed,
    subvolumes,
    wait_mounted,
)
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox.topology import (
    DIRECT_NAME,
    DIRECT_TARGET,
    PROXIED_TARGET,
    PROXY,
)
from orbyt_tests.services import app
from orbyt_tests.services.proxy import (
    BACKEND,
    PROXY_TIMEOUT,
    proxy_on,
    proxy_pid,
    proxy_start,
    proxy_stop,
    proxy_triggered,
    wait_proxy,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.device.emu import Emulator
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

CAPABILITY = "storage/data-disk"
SERVICES_DOC = REPO_DIR / "docs" / "services.md"
# A filesystem's UUID as block info reports it.
UUID = re.compile(r' UUID="([^"]+)"')
LOG = f"{MOUNT}/logs/messages"
SNAPSHOTS = f"{MOUNT}/.snapshots"
SNAPSHOTTED = ("containers", "shares")
# The options the data disk is mounted with, among others
# (ORBYT_DATA_OPTIONS).
MOUNT_OPTIONS = frozenset(
    {"nosuid", "nodev", "compress=zstd:3", "noatime", "space_cache=v2"}
)
KEEP_DAYS = 7
DAYS_RUN = 9  # more than eight days
# The days the system stays off, more than the snapshots' week.
DAYS_OFF = 10
# The lock a set-up or a take-in holds while it runs, held by a test as
# another run would hold it, until the test writes to a FIFO.
DISK_LOCK = "/var/lock/orbyt-data.lock"
LOCK_HELD = scratch("disk-lock-held")
LOCK_TIMEOUT = 30
CRON_TIMEOUT = 90
# How long a line logged takes to reach the persistent log.
LOGGED_TIMEOUT = 30
# The log's and the containers' init scripts, as procd's trigger
# commands name them, and how long the commands that a disk's removal
# and return queue take to run, every service's, one at a time.
LOG_SERVICE = "/etc/init.d/log"
CONTAINERS_SERVICE = "/etc/init.d/orbyt-containers"
TRIGGERS_TIMEOUT = 600
# The Pods' links on podman's bridge.
POD_LINKS = "/sys/class/net/podman0/brif/*"
# How long the app may take to answer once its container runs.
PAGE_TIMEOUT = 30
HEALTHCHECK = (
    "uci set orbyt-ab.healthcheck.total=30 && uci set orbyt-ab.healthcheck.interval=3"
    " && uci commit orbyt-ab && orbyt-healthcheck"
)


def _wait_pod(router: Router) -> None:
    """Wait until the app Pod runs from the data disk as mounted now.

    The container service has then acted on the disk's last removal and
    return: a Pod that runs before it has is about to end.
    """
    until(
        lambda: not router.triggered(CONTAINERS_SERVICE),
        timeout=TRIGGERS_TIMEOUT,
        what="the container service's trigger commands run",
    )
    app.wait_running(router)


def _disk_in(online: Online, disk: Disk) -> Online:
    """Plug the data disk back in if a test left it out; return online.

    The disk is then mounted, with the app Pod on it running.
    """
    if disk.port is None:
        disk.plug(1)
        wait_mounted(online.router)
    _wait_pod(online.router)
    return online


@pytest.fixture
def pod(app_pod: Online, data_disk: Disk) -> Online:
    """Return the module's router online, the data disk in.

    The app Pod is on its data disk.
    """
    return _disk_in(app_pod, data_disk)


@pytest.fixture
def spare(emulator: Emulator, module_router: Router, tmp_path: Path) -> Iterator[Disk]:
    """Provide a second blank disk, pulled out after the test.

    The router has let it go before the next test plugs its own in,
    which could otherwise take the old block device for the new one
    (test-fidelity D8).
    """
    disk = Disk.blank(emulator, tmp_path, "spare")
    yield disk
    if disk.port is not None:
        disk.unplug()
        removed(module_router, disk)


@pytest.fixture(scope="module")
def rebooted(app_pod: Online, data_disk: Disk) -> str:
    """Log a line persistently, then reboot; return the line."""
    pod = _disk_in(app_pod, data_disk)
    router = pod.router
    line = f"before the reboot {time.time_ns()}"
    router.run(f"logger -t data-disk-test {line!r}")
    until(
        lambda: router.returncode(f"grep -qF {line!r} {LOG}") == 0,
        timeout=LOGGED_TIMEOUT,
        what="the line in the persistent log",
    )
    pod.reboot()
    return line


def _pull_out(router: Router, disk: Disk) -> None:
    """Pull the data disk out in use; return once it is unmounted.

    What was not written to it yet is written out first.
    """
    router.run("sync")
    disk.unplug()
    removed(router, disk)
    until(
        lambda: mount_options(router) is None,
        timeout=PLUG_TIMEOUT,
        what=f"{MOUNT} unmounted",
    )


def _back_in(router: Router, disk: Disk) -> None:
    """Plug the data disk in again; return once the app Pod serves.

    Its page is on the disk, gone from a Pod left on the mount before.
    """
    disk.plug(1)
    wait_mounted(router)
    _wait_pod(router)
    page = f"uclient-fetch -q -T 5 -O - http://{app.ADDRESS}/ | grep -qx {app.POD}"
    until(
        lambda: router.returncode(page) == 0,
        timeout=PAGE_TIMEOUT,
        what="the app's page",
    )


def _services(router: Router) -> dict[str, bool]:
    """Return which of the services on the data disk run.

    Asking podman itself would have it create its storage wherever the
    data disk is not: a running container is a conmon.
    """
    return {
        "containers": router.returncode("pidof conmon >/dev/null") == 0,
        "file sharing": router.returncode("pidof ksmbd.mountd >/dev/null") == 0,
        "persistent log": router.returncode(f"test -e {LOG}") == 0,
    }


def _kept(router: Router) -> dict[str, list[str]]:
    """Return the days of each snapshotted subvolume's snapshots.

    The days are read once cron's job is done. The job runs as a child
    of crond, both of its commands.
    """
    if router.returncode('pgrep -P "$(pidof crond)" >/dev/null') == 0:
        return {}
    return {
        subvolume: [
            path.rsplit("/", 1)[1][:8]
            for path in router.run(f"orbyt-snap list {subvolume}").splitlines()
        ]
        for subvolume in SNAPSHOTTED
    }


@spec(CAPABILITY, "Btrfs data disk and subvolume layout", "Check mounts")
def test_the_data_disk_mounts_its_subvolumes(
    rebooted: str, pod: Online, spare: Disk
) -> None:
    del rebooted  # the boot to check
    router = pod.router
    options = mount_options(router)
    assert options is not None
    assert options >= MOUNT_OPTIONS
    assert {*SUBVOLUMES, ".snapshots"} <= subvolumes(router)
    for subvolume in SUBVOLUMES:
        assert (
            router.returncode(f"btrfs subvolume show {MOUNT}/{subvolume} >/dev/null")
            == 0
        )

    # orbyt-data init erases nothing that was not confirmed.
    spare.plug(3)
    assert initialize(router, spare, answer="no") != 0
    assert (
        initialize(router, spare, answer=device(router, spare).removeprefix("/dev/"))
        != 0
    )
    # Nor a disk that was confirmed, while the data disk is mounted.
    assert initialize(router, spare) != 0
    assert spare.blank_still


@spec(CAPABILITY, "Persistent logs on the data disk", "View logs after reboot")
def test_logs_survive_reboot(rebooted: str, pod: Online) -> None:
    router = pod.router
    assert router.returncode(f"cat {LOG}* | grep -qF {rebooted!r}") == 0
    assert router.run("uci get system.@system[0].log_size") == "65536"


@spec(CAPABILITY, "Persistent logs on the data disk", "The log kept in memory")
def test_the_log_in_memory_stays_small(pod: Online) -> None:
    router = pod.router
    # logd's buffer, in KiB, which it would otherwise size by log_size.
    assert router.run("uci get system.@system[0].log_buffer_size") == "1024"
    command = router.run("tr '\\0' ' ' </proc/$(pidof logd)/cmdline").split()
    assert command[command.index("-S") + 1] == "1024", command


@spec(CAPABILITY, "Periodic read-only snapshots", "Manual snapshot")
def test_a_manual_snapshot_is_read_only_and_timed(pod: Online) -> None:
    router = pod.router
    before = int(router.run("date +%s"))
    taken = router.run("orbyt-snap now").splitlines()
    after = int(router.run("date +%s"))
    assert [path.split("/")[-2] for path in taken] == list(SNAPSHOTTED)
    for path in taken:
        at = datetime.strptime(path.rsplit("/", 1)[1], "%Y%m%dT%H%M%SZ").replace(
            tzinfo=UTC
        )
        assert before <= at.timestamp() <= after, path
        assert router.run(f"btrfs property get -ts {path} ro") == "ro=true"
    assert set(router.run("orbyt-snap list").splitlines()) >= set(taken)


def _documented_restore() -> str:
    """Return docs/services.md's commands for restoring a file."""
    text = SERVICES_DOC.read_text(encoding="utf-8")
    section = text.split("### Restore a file from a snapshot", 1)[1]
    block = re.search(r"```sh\n(.*?)```", section, re.DOTALL)
    assert block is not None
    return str(block.group(1))


@spec(CAPABILITY, "Periodic read-only snapshots", "Restore a file from a snapshot")
def test_restore_a_file(pod: Online) -> None:
    router = pod.router
    commands = _documented_restore()
    (file,) = re.findall(r"^file=(\S+)$", commands, re.MULTILINE)
    content = f"{time.time_ns()}"
    path = f"{MOUNT}/shares/{file}"
    router.run(
        f"mkdir -p {path.rsplit('/', 1)[0]} && echo {content} >{path} && orbyt-snap now"
    )
    router.run(f"rm {path}")
    router.run(commands)
    assert router.run(f"cat {path}") == content


@spec(CAPABILITY, "The data disk in the web interface", "The data disk's page")
def test_the_data_disk_page(pod: Online) -> None:
    router = pod.router
    router.run("orbyt-snap now")
    shown = page_answer(router, LUCI_ORBYT, "disk")
    assert shown["mounted"] is True
    found = UUID.search(router.run(f"block info {shown['device']}"))
    assert found is not None
    assert shown["uuid"] == found[1]
    total = int(router.run(f"df -k {MOUNT} | tail -n 1").split()[1])
    assert shown["size"] // 1024 == total
    assert 0 < shown["available"] <= shown["free"] <= shown["size"]
    assert set(SUBVOLUMES) <= set(shown["subvolumes"])
    for subvolume in SNAPSHOTTED:
        listed = router.run(f"orbyt-snap list {subvolume}").splitlines()
        names = sorted((path.rsplit("/", 1)[1] for path in listed), reverse=True)
        assert names, subvolume
        assert shown["snapshots"][subvolume] == names, subvolume
    (own,) = [disk for disk in shown["disks"] if disk["data"]]
    assert own["device"] == shown["device"]


@spec(CAPABILITY, "The data disk in the web interface", "A snapshot from the page")
def test_a_snapshot_from_the_page(pod: Online) -> None:
    router = pod.router
    before = page_answer(router, LUCI_ORBYT, "disk")["snapshots"]
    # A snapshot's name is its second.
    time.sleep(1)
    assert page_answer(router, LUCI_ORBYT, "disk_snapshot")["ok"] is True
    after = page_answer(router, LUCI_ORBYT, "disk")["snapshots"]
    for subvolume in SNAPSHOTTED:
        (new,) = set(after[subvolume]) - set(before[subvolume])
        assert after[subvolume][0] == new, subvolume
        path = f"{SNAPSHOTS}/{subvolume}/{new}"
        assert router.run(f"btrfs property get -ts {path} ro") == "ro=true"


@spec(CAPABILITY, "Periodic read-only snapshots", "Expired snapshots are pruned")
def test_expired_snapshots_are_pruned(pod: Online) -> None:
    router = pod.router
    today = datetime.fromtimestamp(int(router.run("date +%s")), UTC).date()
    dates = [today + timedelta(days=day) for day in range(1, DAYS_RUN + 1)]
    days = [f"{date:%Y%m%d}" for date in dates]
    try:
        for date, day in zip(dates, days, strict=True):
            # Half a minute before the daily job (03:17). cron starts
            # afresh at the new time and runs a job only when its minute
            # begins, never late: a restart still running at 03:17:00 on
            # a busy emulator would miss it.
            router.run(
                f"date -u -s '{date} 03:16:30' >/dev/null && /etc/init.d/cron restart"
            )
            until(
                lambda d=day: d in _kept(router).get("shares", []),
                timeout=CRON_TIMEOUT,
                what=f"the daily job of {date}",
            )
    finally:
        router.run(
            f"date -u -s @{int(time.time())} >/dev/null && /etc/init.d/cron restart"
        )
    assert _kept(router) == dict.fromkeys(SNAPSHOTTED, days[-KEEP_DAYS:])


@spec(CAPABILITY, "Data disk identified by UUID", "Move to another USB port")
def test_moves_to_another_port(pod: Online, data_disk: Disk) -> None:
    def move() -> None:
        data_disk.unplug()
        data_disk.plug(2)

    pod.reboot(while_off=move)
    assert mount_options(pod.router) is not None
    assert {*SUBVOLUMES, ".snapshots"} <= subvolumes(pod.router)


@spec(
    CAPABILITY,
    "Dependent services wait for the mount",
    "Data disk removed while in use",
)
def test_nothing_written_without_the_disk_reaches_the_boot_disk(
    pod: Online, data_disk: Disk
) -> None:
    router = pod.router
    announce(router, data_disk, "remove")
    try:
        until(
            lambda: mount_options(router) is None,
            timeout=PLUG_TIMEOUT,
            what=f"{MOUNT} unmounted",
        )
        # As a podman command that outlived the disk recreates its graph
        # root.
        router.run(
            f"mkdir -p {MOUNT}/containers/storage "
            f"&& touch {MOUNT}/containers/storage/file"
        )
        assert boot_disk_entries(router) == []
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
    for subvolume in SUBVOLUMES:
        assert (
            router.returncode(f"btrfs subvolume show {MOUNT}/{subvolume} >/dev/null")
            == 0
        )


@spec(
    CAPABILITY, "Persistent logs on the data disk", "The data disk back after a removal"
)
def test_the_log_follows_the_data_disk_back(pod: Online, data_disk: Disk) -> None:
    router = pod.router
    # On a busy router, what procd's triggers do on the disk's removal
    # may run only once the disk is back: the test holds it until then.
    with triggers_held(router):
        _pull_out(router, data_disk)
        data_disk.plug(1)
        wait_mounted(router)
    until(
        lambda: not router.triggered(LOG_SERVICE),
        timeout=TRIGGERS_TIMEOUT,
        what="the log service's trigger commands run",
    )
    # The new reader of the log takes the lines logged from its start,
    # a moment after its command: a line each time, until one is in the
    # file.
    back = f"after the disk came back {time.time_ns()}"
    lines = count()

    def is_logged() -> bool:
        router.run(f"logger -t data-disk-test '{back} {next(lines)}'")
        return router.returncode(f"grep -qF {back!r} {LOG}") == 0

    until(is_logged, timeout=LOGGED_TIMEOUT, what="a line in the persistent log")


@spec(
    CAPABILITY,
    "The containers follow the data disk",
    "Data disk pulled out while a Pod runs",
)
def test_the_containers_end_with_the_data_disk(pod: Online, data_disk: Disk) -> None:
    router = pod.router
    assert _services(router)["containers"]
    _pull_out(router, data_disk)
    until(
        lambda: not _services(router)["containers"],
        timeout=TRIGGERS_TIMEOUT,
        what="end of the containers",
    )
    _back_in(router, data_disk)


@spec(
    CAPABILITY,
    "The containers follow the data disk",
    "Data disk pulled out while a Pod starts",
)
def test_a_pod_cut_short_by_the_disk_s_removal_starts_again(
    pod: Online, data_disk: Disk
) -> None:
    router = pod.router
    # podman is held as the Pod's link joins the bridge: the Pod has its
    # address, as podman's state in RAM says, and podman's record on the
    # disk does not yet.
    podman = router.run(
        f"{CONTAINERS_SERVICE} restart"
        f' && until set -- {POD_LINKS} && [ -e "$1" ]; do :; done'
        " && pids=$(pidof podman) && kill -STOP ${pids} && echo ${pids}",
        timeout=app.START_TIMEOUT,
    )
    _pull_out(router, data_disk)
    # It ends there, cleaning nothing up, as it does when its record
    # fails under it.
    router.run(f"kill -KILL {podman} 2>/dev/null || true")
    _back_in(router, data_disk)


@pytest.fixture
def without_disk(app_pod: Online, data_disk: Disk, proxy: Online) -> Online:
    """Return the router booted without the data disk, the proxy on.

    The tests that need it share the boot while the disk stays out.
    """
    del proxy  # enabled, it starts with the boot
    if data_disk.port is not None:
        app_pod.reboot(while_off=data_disk.unplug)
        wait_proxy(app_pod.router)
    return app_pod


@spec(CAPABILITY, "Degraded mode without the data disk", "Boot without the data disk")
def test_boot_without_the_data_disk(without_disk: Online) -> None:
    router = without_disk.router
    client = without_disk.client()
    assert client.probe("tcp", DIRECT_TARGET[0])["address"] == without_disk.wan_address
    assert client.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    resolved = client.probe("resolve", DIRECT_NAME, "--server", router.address)
    assert resolved["answers"] == [DIRECT_TARGET[0]]
    assert mount_options(router) is None
    # The log service restarted without the disk (as any change to the
    # system configuration does) still keeps its file off the boot disk.
    router.run("/etc/init.d/log restart")
    services = _services(router)
    assert not any(services.values()), services
    assert boot_disk_entries(router) == []
    router.run(HEALTHCHECK, timeout=180)
    assert json.loads(router.run(f"cat {HEALTH_RESULT}"))["result"] == "pass"


@spec(
    CAPABILITY, "The proxy's state follows the data disk", "Boot without the data disk"
)
def test_the_proxy_keeps_its_state_in_ram_without_the_data_disk(
    without_disk: Online,
) -> None:
    router = without_disk.router
    proxy_on(router, "RAM")
    assert without_disk.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    assert boot_disk_entries(router) == []


@spec(CAPABILITY, "Data disk identified by UUID", "Insert another disk")
def test_other_disk_is_not_mounted(without_disk: Online, spare: Disk) -> None:
    router = without_disk.router
    # The same label as the data disk, and a filesystem of its own
    # (another UUID).
    spare.plug(3)
    router.run(f"mkfs.btrfs -q -f -L orbytdata {device(router, spare)}", timeout=120)
    spare.unplug()
    removed(router, spare)
    spare.plug(3)
    path = device(router, spare)
    until(
        lambda: path in router.run("block info"),
        timeout=PLUG_TIMEOUT,
        what=f"{path} probed",
    )
    router.run("block mount")
    assert mount_options(router) is None
    assert router.returncode(f"grep -q '^{path} ' /proc/mounts") != 0


@spec(CAPABILITY, "The data disk in the web interface", "A wrong name typed")
def test_a_set_up_with_a_wrong_name_is_refused(
    without_disk: Online, spare: Disk
) -> None:
    router = without_disk.router
    spare.plug(3)
    path = device(router, spare)
    for typed in (path.removeprefix("/dev/"), "", f"{path} "):
        answer = page_answer(
            router, LUCI_ORBYT, "disk_init", {"device": path, "confirm": typed}
        )
        assert answer == {"error": "confirm"}, (typed, answer)
    assert spare.blank_still


@spec(CAPABILITY, "The data disk in the web interface", "A set-up while another runs")
def test_a_set_up_while_another_runs_is_refused(
    without_disk: Online, spare: Disk
) -> None:
    router = without_disk.router
    spare.plug(3)
    path = device(router, spare)
    router.run(f"rm -f {LOCK_HELD} && mkfifo {LOCK_HELD}")
    router.detach(f"flock {DISK_LOCK} cat {LOCK_HELD} >/dev/null")
    try:
        until(
            lambda: page_answer(router, LUCI_ORBYT, "disk")["busy"],
            timeout=LOCK_TIMEOUT,
            what="a set-up's lock held",
        )
        asked = {
            "disk_init": {"device": path, "confirm": path},
            "disk_adopt": {"device": path},
        }
        for operation, arguments in asked.items():
            answer = page_answer(router, LUCI_ORBYT, operation, arguments)
            assert answer == {"error": "running"}, (operation, answer)
        # The command refuses it as well, whoever asks.
        said = router.run(f"echo {path} | orbyt-data init {path} 2>&1; echo status=$?")
        assert "a disk is being set up or taken in already" in said, said
        assert said.endswith("status=1"), said
    finally:
        router.run(f"timeout 10 sh -c 'echo > {LOCK_HELD}'; rm -f {LOCK_HELD}")
    assert spare.blank_still
    until(
        lambda: not page_answer(router, LUCI_ORBYT, "disk")["busy"],
        timeout=LOCK_TIMEOUT,
        what="the lock let go",
    )


@spec(CAPABILITY, "The data disk in the web interface", "A disk set up from the page")
def test_a_disk_set_up_from_the_page(without_disk: Online, spare: Disk) -> None:
    router = without_disk.router
    named = router.run("uci get fstab.orbytdata.uuid")
    spare.plug(3)
    path = device(router, spare)
    listed = {
        disk["device"]: disk
        for disk in page_answer(router, LUCI_ORBYT, "disk")["disks"]
    }
    assert path in listed, listed
    # A blank disk is set up, not taken in.
    assert listed[path]["adoptable"] is False
    answer = page_answer(
        router, LUCI_ORBYT, "disk_init", {"device": path, "confirm": path}
    )
    assert answer == {"ok": True}
    try:
        until(
            lambda: mount_options(router),
            timeout=INIT_TIMEOUT,
            what=f"{path} set up and mounted",
        )
        shown = page_answer(router, LUCI_ORBYT, "disk")
        assert shown["device"] == path
        assert shown["uuid"] not in {None, named}
        assert {*SUBVOLUMES, ".snapshots"} <= subvolumes(router)
    finally:
        # The module's data disk named again, and the router booted
        # without either disk, as the tests without the disk share it.
        router.uci(f"set fstab.orbytdata.uuid={named}", "fstab")
        without_disk.reboot(while_off=spare.unplug)
        wait_proxy(router)


@spec(
    CAPABILITY, "The data disk in the web interface", "An existing data disk taken in"
)
def test_an_existing_data_disk_taken_in_from_the_page(
    without_disk: Online, data_disk: Disk
) -> None:
    router = without_disk.router
    named = router.run("uci get fstab.orbytdata.uuid")
    # A router that names no data disk, as a new or reset one.
    router.uci("delete fstab.orbytdata.uuid\nset fstab.orbytdata.enabled=0", "fstab")
    data_disk.plug(1)
    path = device(router, data_disk)
    until(
        lambda: path in router.run("block info"),
        timeout=PLUG_TIMEOUT,
        what=f"{path} probed",
    )
    assert mount_options(router) is None
    listed = {
        disk["device"]: disk
        for disk in page_answer(router, LUCI_ORBYT, "disk")["disks"]
    }
    assert listed[path]["adoptable"] is True, listed
    answer = page_answer(router, LUCI_ORBYT, "disk_adopt", {"device": path})
    assert answer == {"ok": True}
    wait_mounted(router)
    assert router.run("uci get fstab.orbytdata.uuid") == named
    assert router.run("uci get fstab.orbytdata.enabled") == "1"
    # What it held, the app Pod's declaration, is there and starts.
    assert router.returncode(f"test -s {app.PODS}/{app.POD}.yaml") == 0
    app.wait_running(router)


@spec(CAPABILITY, "Dependent services wait for the mount", "Data disk mounts late")
def test_data_disk_mounts_late(without_disk: Online, data_disk: Disk) -> None:
    router = without_disk.router
    services = _services(router)
    assert not any(services.values()), services
    data_disk.plug(1)
    wait_mounted(router)
    app.wait_running(router)
    until(
        lambda: all(_services(router).values()),
        timeout=app.START_TIMEOUT,
        what="every service on the data disk",
    )
    assert boot_disk_entries(router) == []


@spec(
    CAPABILITY,
    "The proxy's state follows the data disk",
    "Data disk mounted and unmounted",
)
def test_the_proxy_s_state_follows_the_data_disk(
    pod: Online, data_disk: Disk, proxy: Online
) -> None:
    del proxy  # the proxy on, its state where the disk is
    router = pod.router
    proxy_on(router, "data disk")
    announce(router, data_disk, "remove")
    try:
        until(
            lambda: mount_options(router) is None,
            timeout=PLUG_TIMEOUT,
            what=f"{MOUNT} unmounted",
        )
        proxy_on(router, "RAM")
        assert boot_disk_entries(router) == []
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
    proxy_on(router, "data disk")
    assert pod.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "The proxy's state follows the data disk",
    "Proxy stopped as the data disk goes",
)
def test_a_proxy_stopped_as_the_disk_goes_stays_stopped(
    pod: Online, data_disk: Disk, proxy: Online
) -> None:
    del proxy  # the proxy on, its state where the disk is
    router = pod.router
    proxy_on(router, "data disk")
    # The backend held still, as one slow to shut down is: procd's stop
    # of it waits for its term timeout, through procd's run of the
    # unmount's command.
    router.run(f"kill -STOP {proxy_pid(router)}")
    announce(router, data_disk, "remove")
    try:
        # The backend's restart off the disk queued, and the backend
        # stopped before procd has run it.
        until(
            lambda: proxy_triggered(router),
            timeout=PLUG_TIMEOUT,
            every=0.2,
            what=f"{BACKEND.name}'s trigger command for the unmount",
        )
        proxy_stop(router)
        until(
            lambda: not proxy_triggered(router),
            timeout=PROXY_TIMEOUT,
            what=f"{BACKEND.name}'s trigger commands run",
        )
        assert not proxy_pid(router)
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
        proxy_start(router)


@spec(CAPABILITY, "Periodic read-only snapshots", "Snapshots after a long time off")
def test_snapshots_outlast_a_long_time_off(pod: Online) -> None:
    router = pod.router
    # The daily job's command, as root's crontab runs it.
    (job,) = [
        line.split(maxsplit=5)[5]
        for line in router.run(f"cat {CRONTAB}").splitlines()
        if "orbyt-snap" in line
    ]
    # Other tests may have left snapshots, of days still to come among
    # them: the scenario starts without any.
    router.run(
        f"for s in {SNAPSHOTS}/*/*; "
        'do [ ! -d "$s" ] || btrfs -q subvolume delete "$s"; done'
    )
    today = datetime.fromtimestamp(int(router.run("date +%s")), UTC).date()
    dates = [today + timedelta(days=day) for day in range(1, KEEP_DAYS + 1)]
    back = dates[-1] + timedelta(days=DAYS_OFF + 1)
    try:
        for date in [*dates, back]:
            # Off the job's own minute, so that cron does not run it
            # meanwhile.
            router.run(f"date -u -s '{date} 04:00:00' >/dev/null && {job}", timeout=120)
    finally:
        router.run(f"date -u -s @{int(time.time())} >/dev/null")
    days = [f"{date:%Y%m%d}" for date in [*dates[-(KEEP_DAYS - 1) :], back]]
    assert _kept(router) == dict.fromkeys(SNAPSHOTTED, days)
