"""storage/data-disk: the USB data disk, and what waits for it.

The disk is found by its UUID, in whatever port; what runs from it
starts when it comes, late or back after a removal in use, and ends
when it goes; the router works without it.
"""

import json
import shlex
import time
from itertools import count
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import HEALTH_RESULT, scratch
from orbyt_tests.device.procd import triggers_held
from orbyt_tests.device.storage import (
    BTRFS_FAILS,
    INIT_TIMEOUT,
    MOUNT,
    PLUG_TIMEOUT,
    SUBVOLUMES,
    Disk,
    adopt,
    announce,
    boot_disk_entries,
    device,
    failing_btrfs,
    initialize_result,
    mount_options,
    removed,
    subvolumes,
    wait_mounted,
)
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import (
    DIRECT_NAME,
    DIRECT_TARGET,
    PROXIED_TARGET,
    PROXY,
)
from orbyt_tests.services import app, dependents
from orbyt_tests.services.proxy import wait_proxy

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

CAPABILITY = "storage/data-disk"
# The options the data disk is mounted with, among others
# (ORBYT_DATA_OPTIONS).
MOUNT_OPTIONS = frozenset(
    {"nosuid", "nodev", "compress=zstd:3", "noatime", "space_cache=v2"}
)
# How long a line logged takes to reach the persistent log.
LOGGED_TIMEOUT = 60
# The log's init script, as procd's trigger commands name it.
LOG_SERVICE = "/etc/init.d/log"
# The directories that mktemp made.
TEMPORARY = "ls -d /tmp/tmp.* 2>/dev/null || true"
NETAVARK = "/usr/lib/podman/netavark"
STOPPED_PODMAN = scratch("stopped-podman")
PAUSE_PODMAN = (
    "#!/bin/sh\n"
    f'/rom{NETAVARK} "$@"\n'
    "status=$?\n"
    'case " $* " in\n'
    f'  *" setup "*) echo "${{PPID}}" >{STOPPED_PODMAN} && kill -STOP "${{PPID}}" ;;\n'
    "esac\n"
    'exit "${status}"\n'
)
HEALTHCHECK = (
    "uci set orbyt-ab.healthcheck.total=30 && uci set orbyt-ab.healthcheck.interval=3"
    " && uci commit orbyt-ab && orbyt-healthcheck"
)


def _log_file_running(router: Router) -> bool:
    """Return whether procd runs the persistent log reader at rest."""
    return not router.triggered(LOG_SERVICE) and any(
        instance.pid is not None and dependents.LOG in instance.command
        for instance in router.instances("log").values()
    )


@pytest.fixture(scope="module")
def rebooted(app_pod: Online) -> str:
    """Log a line persistently, then reboot; return the line."""
    router = app_pod.router
    until(
        lambda: _log_file_running(router),
        timeout=dependents.TRIGGERS_TIMEOUT,
        what="the persistent log reader running",
        notes=lambda: [str(router.trigger_commands()), str(router.instances("log"))],
    )
    line = f"before the reboot {time.time_ns()}"
    lines = count()

    def is_logged() -> bool:
        router.run(f"logger -t data-disk-test '{line} {next(lines)}'")
        return router.returncode(f"grep -qF {line!r} {dependents.LOG}") == 0

    until(is_logged, timeout=LOGGED_TIMEOUT, what="the line in the persistent log")
    app_pod.reboot()
    return line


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
    spare_path = device(router, spare)
    for answer in ("no", spare_path.removeprefix("/dev/")):
        status, said = initialize_result(router, spare, answer=answer)
        assert status != 0
        assert f"orbyt-data: not confirmed; {spare_path} is untouched" in said, said
    # Nor a disk that was confirmed, while the data disk is mounted.
    status, said = initialize_result(router, spare)
    assert status != 0
    assert (
        f"orbyt-data: a data disk is mounted at {MOUNT} already;"
        f" {spare_path} is untouched" in said
    ), said
    assert spare.blank_still


@spec(CAPABILITY, "Persistent logs on the data disk", "View logs after reboot")
def test_logs_survive_reboot(rebooted: str, pod: Online) -> None:
    router = pod.router
    assert router.returncode(f"cat {dependents.LOG}* | grep -qF {rebooted!r}") == 0
    assert router.run("uci get system.@system[0].log_size") == "65536"


@spec(CAPABILITY, "Persistent logs on the data disk", "The log kept in memory")
def test_the_log_in_memory_stays_small(pod: Online) -> None:
    router = pod.router
    # logd's buffer, in KiB, which it would otherwise size by log_size.
    assert router.run("uci get system.@system[0].log_buffer_size") == "1024"
    command = router.run("tr '\\0' ' ' </proc/$(pidof logd)/cmdline").split()
    assert command[command.index("-S") + 1] == "1024", command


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
        dependents.pull_out(router, data_disk)
        data_disk.plug(1)
        wait_mounted(router)
    until(
        lambda: not router.triggered(LOG_SERVICE),
        timeout=dependents.TRIGGERS_TIMEOUT,
        what="the log service's trigger commands run",
    )
    # The new reader of the log takes the lines logged from its start,
    # a moment after its command: a line each time, until one is in the
    # file.
    back = f"after the disk came back {time.time_ns()}"
    lines = count()

    def is_logged() -> bool:
        router.run(f"logger -t data-disk-test '{back} {next(lines)}'")
        return router.returncode(f"grep -qF {back!r} {dependents.LOG}") == 0

    until(is_logged, timeout=LOGGED_TIMEOUT, what="a line in the persistent log")


@spec(
    CAPABILITY,
    "The containers follow the data disk",
    "Data disk pulled out while a Pod runs",
)
def test_the_containers_end_with_the_data_disk(pod: Online, data_disk: Disk) -> None:
    router = pod.router
    assert dependents.running(router)["containers"]
    dependents.pull_out(router, data_disk)
    try:
        until(
            lambda: not dependents.running(router)["containers"],
            timeout=dependents.TRIGGERS_TIMEOUT,
            what="end of the containers",
        )
    finally:
        dependents.plug_in(router, data_disk)


@spec(
    CAPABILITY,
    "The containers follow the data disk",
    "Data disk pulled out while a Pod starts",
)
def test_a_pod_cut_short_by_the_disk_s_removal_starts_again(
    pod: Online, data_disk: Disk
) -> None:
    router = pod.router
    # Hold podman inside netavark setup right after the Pod's link and
    # address are created in RAM and before podman writes its started
    # state to the data disk.
    podman = ""
    router.run(
        f"rm -f {STOPPED_PODMAN}"
        f" && printf %s {shlex.quote(PAUSE_PODMAN)} >{NETAVARK}"
        f" && chmod +x {NETAVARK}"
    )
    try:
        podman = router.run(
            f"{app.SERVICE} restart"
            f" && until [ -s {STOPPED_PODMAN} ]; do ucode -e 'sleep(50)'; done"
            f" && cat {STOPPED_PODMAN}",
            timeout=app.START_TIMEOUT,
        ).strip()
        dependents.pull_out(router, data_disk)
    finally:
        router.run(f"cp -a /rom{NETAVARK} {NETAVARK} && rm -f {STOPPED_PODMAN}")
        if podman:
            # Terminate the stopped podman without cleanup, simulating
            # an abrupt write failure on disk removal, and ensure no
            # stopped process remains before reattaching the disk.
            router.run(
                f"kill -KILL {podman} 2>/dev/null || true;"
                f" kill -CONT {podman} 2>/dev/null || true"
            )
        dependents.plug_in(router, data_disk)


@spec(CAPABILITY, "Degraded mode without the data disk", "Boot without the data disk")
def test_boot_without_the_data_disk(proxy: Online, without_disk: Online) -> None:
    del proxy  # enabled before, it starts with the boot
    router = without_disk.router
    wait_proxy(router)
    client = without_disk.client()
    assert client.probe("tcp", DIRECT_TARGET[0])["address"] == without_disk.wan_address
    assert client.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    resolved = client.probe("resolve", DIRECT_NAME, "--server", router.address)
    assert resolved["answers"] == [DIRECT_TARGET[0]]
    assert mount_options(router) is None
    # The log service restarted without the disk (as any change to the
    # system configuration does) still keeps its file off the boot disk.
    router.run("/etc/init.d/log restart")
    services = dependents.running(router)
    assert not any(services.values()), services
    assert boot_disk_entries(router) == []
    router.run(HEALTHCHECK, timeout=180)
    assert json.loads(router.run(f"cat {HEALTH_RESULT}"))["result"] == "pass"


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


@spec(
    CAPABILITY,
    "A set-up that fails leaves nothing behind",
    "Set-up that fails halfway",
)
def test_a_set_up_that_fails_leaves_nothing(without_disk: Online, spare: Disk) -> None:
    router = without_disk.router
    spare.plug(3)
    path = device(router, spare)
    broken = failing_btrfs(router)
    before = (router.run(TEMPORARY), router.run("uci export fstab"))
    said = router.run(
        f"echo {path} | PATH={broken}:$PATH orbyt-data init {path} 2>&1;"
        " echo status=$?",
        timeout=INIT_TIMEOUT,
    )
    assert BTRFS_FAILS in said, said
    assert said.endswith("status=1"), said
    assert router.returncode(f"grep -q '^{path} ' /proc/mounts") != 0
    assert (router.run(TEMPORARY), router.run("uci export fstab")) == before


@spec(
    CAPABILITY,
    "An interrupted set-up is completed by adoption",
    "Set-up cut short by a power cut",
)
def test_a_set_up_cut_short_is_completed(for_spare: Online, spare: Disk) -> None:
    router = for_spare.router
    spare.plug(3)
    path = device(router, spare)
    # What a power cut amid the subvolumes leaves.
    top = scratch("cut-short")
    router.run(
        f"mkfs.btrfs -q -f -L orbytdata {path}"
        f" && mkdir {top} && mount -t btrfs {path} {top}"
        f" && btrfs -q subvolume create {top}/containers"
        f" && echo kept >{top}/containers/file"
        f" && umount {top} && rmdir {top}",
        timeout=INIT_TIMEOUT,
    )
    assert adopt(router, spare) == 0
    assert {*SUBVOLUMES, ".snapshots"} <= subvolumes(router)
    assert router.run(f"cat {MOUNT}/containers/file") == "kept"
    router.run("orbyt-snap now")


@spec(CAPABILITY, "Dependent services wait for the mount", "Data disk mounts late")
def test_data_disk_mounts_late(without_disk: Online, data_disk: Disk) -> None:
    router = without_disk.router
    services = dependents.running(router)
    assert not any(services.values()), services
    data_disk.plug(1)
    wait_mounted(router)
    app.wait_running(router)
    until(
        lambda: all(dependents.running(router).values()),
        timeout=app.START_TIMEOUT,
        what="every service on the data disk",
    )
    assert boot_disk_entries(router) == []
