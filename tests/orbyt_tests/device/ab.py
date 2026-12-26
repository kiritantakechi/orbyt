"""The A/B slots as the tests see them (r4s-ab-rollback D1, D4).

Everything goes through the router: the running slot from the kernel
command line, U-Boot variables through fw_printenv and fw_setenv, and
checksums of disk regions read with dd, so a test can tell which slot
booted and what an upgrade wrote without stopping the emulator.
"""

import shlex
from typing import TYPE_CHECKING

from orbyt_tests.device.shell import BOOT_TIMEOUT
from orbyt_tests.model import erofs
from orbyt_tests.model.image import SLOT_PARTITIONS

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router

# The emulator's boot disk, an SD card or an eMMC on its SD host
# controller.
BOOT_DEVICE = "/dev/mmcblk0"
# The copies of the U-Boot environment on the boot disk
# (r4s-ab-rollback D1, trial-boot-resilience D1): their offsets and
# their size in bytes.
ENV_COPIES, ENV_SIZE = (0x3F8000, 0x400000), 0x8000
# A copy's serial flag, after its CRC: U-Boot reads the valid copy with
# the higher.
ENV_FLAG = 4
# Where fw_printenv and fw_setenv read where the copies are: a device,
# an offset and a size to a line.
FW_ENV = "/etc/fw_env.config"
# The area U-Boot and the partition table occupy before boot-A, without
# the environment: MBR, loader (sector 64 on) and u-boot.itb (8 MiB on).
BOOT_AREA = ((0, 0x200), (0x8000, ENV_COPIES[0]), (0x800000, 0x2000000))
READ_BLOCK = 1 << 20
# The boots U-Boot gives a slot on trial before it falls back
# (CONFIG_BOOTCOUNT_BOOTLIMIT, orbyt-slot's BOOTLIMIT).
BOOT_LIMIT = 3
# How long the router may take to check an upgrade image, whose every
# byte it reads for the signature, the metadata and the members in turn:
# on a slow runner over 120 s (run 50963084081, r4s).
VALIDATION_LIMIT = 300
# How long an upgrade may take until the router is back: sysupgrade
# checks the image and procd checks it once more, and the slot is
# written and booted within the time any boot has.
UPGRADE_TIMEOUT = 2 * VALIDATION_LIMIT + BOOT_TIMEOUT
# How long a trial boot may take until the health check confirms it.
CONFIRM_TIMEOUT = 400


def slot(router: Router) -> str:
    """Return the slot the router runs from, a or b."""
    arguments = router.run("cat /proc/cmdline").split()
    (running,) = [
        argument.removeprefix("orbyt.slot=")
        for argument in arguments
        if argument.startswith("orbyt.slot=")
    ]
    return running


def other(running: str) -> str:
    """Return the other slot."""
    return "b" if running == "a" else "a"


def status(router: Router) -> dict[str, str]:
    """Return what ``orbyt-slot status`` shows, by its lines' names."""
    lines = router.run("orbyt-slot status").splitlines()
    return dict(line.split(": ", 1) for line in lines)


def wait_confirmed(router: Router, which: str) -> None:
    """Wait until the health check confirms the trial slot ``which``."""
    router.wait_logged(
        f"slot {which} passed its trial boot and is confirmed",
        by="orbyt-healthcheck",
        timeout=CONFIRM_TIMEOUT,
        every=2,
    )


def getenv(router: Router, name: str) -> str | None:
    """Return a stored U-Boot variable, or None when it is not set."""
    code = router.returncode(f"fw_printenv -n {name} >/dev/null 2>&1")
    return router.run(f"fw_printenv -n {name}") if code == 0 else None


def setenv(router: Router, **variables: str | int) -> None:
    """Write U-Boot variables with the router's own helper.

    The helper is the one orbyt-slot and sysupgrade use.

    Each value is one word for the helper, whatever spaces it holds.
    """
    pairs = " ".join(
        f"{name} {shlex.quote(str(value))}" for name, value in variables.items()
    )
    router.run(f". /lib/functions/orbyt-ab.sh && orbyt_ab_setenv {pairs}")


def newest_env_copy(router: Router) -> int:
    """Return the offset of the environment copy the latest write used.

    Each write goes to the other copy with a serial flag one higher, so
    the newest copy holds the higher flag, counting on from 255 to 0.
    """
    flags = {
        offset: int(
            router.run(
                f"dd if={BOOT_DEVICE} bs=1 skip={offset + ENV_FLAG} count=1 2>/dev/null"
                " | hexdump -e '1/1 \"%u\"'"
            )
        )
        for offset in ENV_COPIES
    }
    first, second = (flags[offset] for offset in ENV_COPIES)
    return ENV_COPIES[1] if (second - first) % 256 == 1 else ENV_COPIES[0]


def region_sha256(router: Router, device: str, start: int, end: int) -> str:
    """Return the SHA-256 of bytes ``start`` to ``end`` of a device.

    The device is a block device.

    dd reads in the largest block (up to 1 MiB) both ends are a multiple
    of: a sector at a time, the emulated boot disk takes minutes for a
    slot.
    """
    block = READ_BLOCK
    while start % block or end % block:
        block //= 2
    return router.run(
        f"dd if={device} bs={block} skip={start // block}"
        f" count={(end - start) // block}"
        " 2>/dev/null | sha256sum | cut -d' ' -f1",
        timeout=300,
    )


def partition(number: int) -> str:
    """Return the device of a partition of the boot disk."""
    return f"{BOOT_DEVICE}p{number}"


def erofs_size(router: Router, device: str) -> int:
    """Return the size of the EROFS image a partition starts with."""
    superblock = router.run(
        f"dd if={device} bs={erofs.SUPERBLOCK} skip=1 count=1 2>/dev/null"
        " | hexdump -v -e '1/1 \"%02x\"'"
    )
    return erofs.size(bytes.fromhex(superblock))


def slot_sha256(router: Router, which: str) -> dict[str, str]:
    """Checksums of what an upgrade must not touch in a slot.

    These are the slot's boot partition and its system.
    """
    boot, root = (partition(number) for number in SLOT_PARTITIONS[which])
    size = (
        int(router.run(f"cat /sys/class/block/{boot.removeprefix('/dev/')}/size")) * 512
    )
    return {
        "boot": region_sha256(router, boot, 0, size),
        "system": region_sha256(router, root, 0, erofs_size(router, root)),
    }


def boot_area_sha256(router: Router) -> str:
    """Checksum of the partition table, loader and U-Boot.

    The environment is not part of it.
    """
    return ",".join(
        region_sha256(router, BOOT_DEVICE, start, end) for start, end in BOOT_AREA
    )
