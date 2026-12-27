"""storage/data-disk: the data disk's page in the web interface.

Its backend's operations, called as the page calls them: a snapshot
taken, a disk set up and an existing one taken in.
"""

import re
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.storage import (
    INIT_TIMEOUT,
    MOUNT,
    PLUG_TIMEOUT,
    SNAPSHOTS,
    SNAPSHOTTED,
    SUBVOLUMES,
    Disk,
    device,
    mount_options,
    subvolumes,
    wait_mounted,
)
from orbyt_tests.model.poll import until
from orbyt_tests.services import app

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

CAPABILITY = "storage/data-disk"
# A filesystem's UUID as block info reports it.
UUID = re.compile(r' UUID="([^"]+)"')
# The lock a set-up or a take-in holds while it runs, held by a test as
# another run would hold it, until the test writes to a FIFO.
DISK_LOCK = "/var/lock/orbyt-data.lock"
LOCK_HELD = scratch("disk-lock-held")
LOCK_TIMEOUT = 30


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
    existing = {name for names in before.values() for name in names}
    # Snapshots are named by their UTC second on the router; wait only
    # if an existing snapshot already occupies the current second.
    until(
        lambda: router.run("date -u +%Y%m%dT%H%M%SZ") not in existing,
        timeout=10,
        every=0.2,
        what="a distinct UTC second on the router's clock",
    )
    assert page_answer(router, LUCI_ORBYT, "disk_snapshot")["ok"] is True
    after = page_answer(router, LUCI_ORBYT, "disk")["snapshots"]
    for subvolume in SNAPSHOTTED:
        (new,) = set(after[subvolume]) - set(before[subvolume])
        assert after[subvolume][0] == new, subvolume
        path = f"{SNAPSHOTS}/{subvolume}/{new}"
        assert router.run(f"btrfs property get -ts {path} ro") == "ro=true"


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


@spec(
    CAPABILITY, "The data disk in the web interface", "An existing data disk taken in"
)
def test_an_existing_data_disk_taken_in_from_the_page(
    without_disk: Online, data_disk: Disk
) -> None:
    router = without_disk.router
    named = router.run("uci get fstab.orbytdata.uuid")
    # Simulate a fresh or factory-reset router with no configured data
    # disk UUID.
    router.uci("delete fstab.orbytdata.uuid\nset fstab.orbytdata.enabled=0", "fstab")
    try:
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
    finally:
        if router.try_run("uci -q get fstab.orbytdata.uuid") != named:
            router.uci(
                f"set fstab.orbytdata.uuid={named}\nset fstab.orbytdata.enabled=1",
                "fstab",
            )
