"""Emulated USB UAS data disk management on the router.

Represents a sparse raw disk image attached to QEMU's xHCI controller as
a UAS SCSI device identified by its SCSI product string. ``initialize``
drives interactive ``orbyt-data init``, while ``announce`` synthesizes
``add``/``remove`` block uevents without detaching the virtual USB port.
"""

import shlex
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from orbyt_tests.device.emu import Emulator
    from orbyt_tests.device.router import Router

MOUNT = "/mnt/data"
# Overlay upper-layer directory underlying the /mnt/data mount point.
BOOT_DISK = f"/overlay/upper{MOUNT}"
SUBVOLUMES = ("containers", "downloads", "shares", "logs")
# Subvolumes snapshotted by orbyt-snap and their snapshot root.
SNAPSHOTTED = ("containers", "shares")
SNAPSHOTS = f"{MOUNT}/.snapshots"
# Sparse image capacity; only written blocks allocate host storage.
SIZE = 8 << 30
PLUG_TIMEOUT = 60
INIT_TIMEOUT = 120
# How long a disk may take to leave its mount point, in seconds.
UNMOUNT_TIMEOUT = 30
# Diagnostic stderr message emitted by the failing-btrfs test shim.
BTRFS_FAILS = "btrfs fails for the test"


# Mutable: plug() and unplug() update port in place.
@dataclass(slots=True)
class Disk:
    """Sparse USB SSD image hot-plugged into the emulator."""

    emulator: Emulator
    name: str
    image: Path
    port: int | None = None

    @classmethod
    def blank(cls, emulator: Emulator, directory: Path, name: str) -> Self:
        """Create a sparse blank disk image with product ``name``."""
        image = directory / f"{name}.raw"
        with image.open("xb") as file:
            file.truncate(SIZE)
        return cls(emulator, name, image)

    def plug(self, port: int) -> None:
        """Hot-plug the disk into xHCI ``port``."""
        self.emulator.plug_disk(self.name, self.image, port)
        self.port = port

    def unplug(self) -> None:
        """Unplug the disk if currently attached."""
        if self.port is not None:
            self.emulator.unplug_disk(self.name)
            self.port = None

    @property
    def blank_still(self) -> bool:
        """Return whether zero blocks are allocated in ``image``."""
        return self.image.stat().st_blocks == 0


def _models(disk: Disk) -> str:
    """Return the command matching ``disk``'s sysfs SCSI model file."""
    return (
        f"grep -l {shlex.quote(f'^{disk.name} *$')} /sys/block/sd*/device/model || true"
    )


def device(router: Router, disk: Disk) -> str:
    """Wait for ``disk``'s block device on ``router`` and return it."""
    model = until(
        lambda: router.run(_models(disk)),
        timeout=PLUG_TIMEOUT,
        what=f"{disk.name}'s block device",
    )
    return f"/dev/{model.split('/')[3]}"


def removed(router: Router, disk: Disk) -> None:
    """Wait until the guest kernel removes ``disk``'s block device node.

    Guest sysfs teardown lags QMP unplug slightly; waiting prevents a
    subsequent ``device()`` call from observing the stale node.
    """
    until(
        lambda: router.run(_models(disk)) == "",
        timeout=PLUG_TIMEOUT,
        what=f"{disk.name}'s block device gone",
    )


def announce(router: Router, disk: Disk, action: str) -> None:
    """Have the kernel announce ``action`` (add, remove) for ``disk``.

    The announcement is for the disk's block device.

    The hotplug handlers then mount or unmount it as they do for a plug
    or an unplug; a removal is preceded by a sync, as nothing can write
    to it after.
    """
    name = device(router, disk).removeprefix("/dev/")
    router.run(f"sync && echo {shlex.quote(action)} >/sys/class/block/{name}/uevent")


def interrupt(router: Router, disk: Disk) -> None:
    """Take ``disk`` away and have it back at once, as a loose cable.

    It is mounted again before what its removal sets off has run: procd
    waits a second after the last event for it.
    """
    uevent = f"/sys/class/block/{device(router, disk).removeprefix('/dev/')}/uevent"
    router.run(
        f"sync && echo remove >{uevent}"
        f" && end=$(($(date +%s) + {UNMOUNT_TIMEOUT}))"
        f" && while grep -q ' {MOUNT} ' /proc/mounts; do"
        ' [ "$(date +%s)" -lt "$end" ] || exit 1; done'
        f" && echo add >{uevent}"
    )


def boot_disk_entries(router: Router) -> list[str]:
    """Return what the boot disk holds at the data mount point."""
    return router.run(f"ls -A {BOOT_DISK} 2>/dev/null || true").split()


def mount_options(router: Router) -> set[str] | None:
    """Return the data disk's mount options, or None if unmounted."""
    options = router.run(
        f'awk \'$2 == "{MOUNT}" && $3 == "btrfs" {{ print $4 }}\' /proc/mounts'
    )
    return set(options.split(",")) if options else None


def wait_mounted(router: Router) -> set[str]:
    """Wait until the data disk is mounted; return its mount options."""
    return until(
        lambda: mount_options(router), timeout=PLUG_TIMEOUT, what=f"{MOUNT} mounted"
    )


@contextmanager
def write_protected(router: Router) -> Generator[None]:
    """Have the data disk's top-level directory take no writes.

    btrfs refuses them with EROFS, as on a disk mounted read-only; what
    has files open there and the subvolumes below are not disturbed.
    """
    protect = f"btrfs property set -ts {MOUNT} ro"
    router.run(f"{protect} true")
    try:
        yield
    finally:
        router.run(f"{protect} false")


def initialize_result(
    router: Router, disk: Disk, answer: str | None = None
) -> tuple[int, str]:
    """Run ``orbyt-data init`` on ``disk``; return status and output.

    The confirmation answer defaults to the device's full path unless
    ``answer`` overrides it.
    """
    path = device(router, disk)
    typed = shlex.quote(path if answer is None else answer)
    lines = router.run(
        f"echo {typed} | orbyt-data init {path} 2>&1; echo $?",
        timeout=INIT_TIMEOUT,
    ).splitlines()
    return int(lines[-1]), "\n".join(lines[:-1])


def initialize(router: Router, disk: Disk, answer: str | None = None) -> int:
    """Run ``orbyt-data init`` on ``disk``; return its exit status."""
    return initialize_result(router, disk, answer=answer)[0]


def failing_btrfs(router: Router) -> str:
    """Give the router a ``btrfs`` that fails, saying BTRFS_FAILS.

    Return its directory, which goes first on the PATH of the command
    that is to meet it.
    """
    directory = scratch("failing-btrfs")
    router.run(
        f"mkdir -p {directory}"
        f" && printf '#!/bin/sh\\necho {BTRFS_FAILS} >&2\\nexit 1\\n'"
        f" >{directory}/btrfs && chmod +x {directory}/btrfs"
    )
    return directory


def adopt(router: Router, disk: Disk) -> int:
    """Run ``orbyt-data adopt`` on ``disk``; return its exit status.

    As an administrator takes an existing data disk in on a reset
    router.
    """
    path = device(router, disk)
    return router.returncode(
        f"orbyt-data adopt {shlex.quote(path)}", timeout=INIT_TIMEOUT
    )


def subvolumes(router: Router) -> set[str]:
    """Return the data disk's subvolume paths, relative to its top."""
    listing = router.run(f"btrfs subvolume list {MOUNT}")
    return {line.split(" path ", 1)[1] for line in listing.splitlines()}
