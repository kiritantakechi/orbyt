"""A/B firmware slot inspection and U-Boot environment helpers.

Inspects the active slot from ``/proc/cmdline``, reads and writes
redundant U-Boot environment copies via ``fw_printenv`` and
``orbyt_ab_setenv``, and hashes raw partition regions over SSH so tests
verify slot state without halting the emulator.
"""

import shlex
from typing import TYPE_CHECKING

from orbyt_tests.device.shell import BOOT_TIMEOUT
from orbyt_tests.model import erofs
from orbyt_tests.model.image import SLOT_PARTITIONS

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router

# Emulated SD/eMMC boot disk device on the guest SDHCI controller.
BOOT_DEVICE = "/dev/mmcblk0"
# Redundant U-Boot environment offsets and byte size on the boot disk.
ENV_COPIES, ENV_SIZE = (0x3F8000, 0x400000), 0x8000
# Byte offset of the monotonic redundancy serial flag following the CRC.
ENV_FLAG = 4
# Configuration file mapping device, offset, and size for fw_printenv.
FW_ENV = "/etc/fw_env.config"
# Bootloader regions preceding boot-A excluding the U-Boot environment:
# MBR, SPL/loader (from sector 64), and u-boot.itb (from 8 MiB).
BOOT_AREA = ((0, 0x200), (0x8000, ENV_COPIES[0]), (0x800000, 0x2000000))
READ_BLOCK = 1 << 20
# Trial boot attempts allowed by U-Boot before automatic fallback
# (CONFIG_BOOTCOUNT_BOOTLIMIT / orbyt-slot BOOTLIMIT).
BOOT_LIMIT = 3
# Upper bound for full-image signature, metadata, and member validation
# under software emulation.
VALIDATION_LIMIT = 300
# Total upgrade budget: sysupgrade check + procd re-check + boot.
UPGRADE_TIMEOUT = 2 * VALIDATION_LIMIT + BOOT_TIMEOUT
# Maximum wait for orbyt-healthcheck to confirm a trial boot.
CONFIRM_TIMEOUT = 400


def slot(router: Router) -> str:
    """Return the active boot slot identifier (``a`` or ``b``)."""
    arguments = router.run("cat /proc/cmdline").split()
    (running,) = [
        argument.removeprefix("orbyt.slot=")
        for argument in arguments
        if argument.startswith("orbyt.slot=")
    ]
    return running


def other(running: str) -> str:
    """Return the inactive counterpart of slot ``running``."""
    return "b" if running == "a" else "a"


def status(router: Router) -> dict[str, str]:
    """Return ``orbyt-slot status`` parsed as key-value pairs."""
    lines = router.run("orbyt-slot status").splitlines()
    return dict(line.split(": ", 1) for line in lines)


def wait_confirmed(router: Router, which: str) -> None:
    """Wait until ``orbyt-healthcheck`` confirms slot ``which``."""
    router.wait_logged(
        f"slot {which} passed its trial boot and is confirmed",
        by="orbyt-healthcheck",
        timeout=CONFIRM_TIMEOUT,
        every=2,
    )


def getenv(router: Router, name: str) -> str | None:
    """Return stored U-Boot variable ``name``, or None if unset."""
    code = router.returncode(f"fw_printenv -n {name} >/dev/null 2>&1")
    return router.run(f"fw_printenv -n {name}") if code == 0 else None


def setenv(router: Router, **variables: str | int) -> None:
    """Set U-Boot environment ``variables`` via ``orbyt_ab_setenv``."""
    pairs = " ".join(
        f"{name} {shlex.quote(str(value))}" for name, value in variables.items()
    )
    router.run(f". /lib/functions/orbyt-ab.sh && orbyt_ab_setenv {pairs}")


def newest_env_copy(router: Router) -> int:
    """Return the offset of the most recently written U-Boot env copy.

    Each write alternates copies and increments the 8-bit serial flag
    modulo 256.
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
    """Return the SHA-256 digest of ``device`` bytes ``[start, end)``.

    Reads using the largest power-of-two block size (up to 1 MiB)
    dividing both ``start`` and ``end`` to avoid sector-by-sector I/O.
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
    """Return the block device path for boot partition ``number``."""
    return f"{BOOT_DEVICE}p{number}"


def erofs_size(router: Router, device: str) -> int:
    """Return the byte size of the EROFS image starting ``device``."""
    superblock = router.run(
        f"dd if={device} bs={erofs.SUPERBLOCK} skip=1 count=1 2>/dev/null"
        " | hexdump -v -e '1/1 \"%02x\"'"
    )
    return erofs.size(bytes.fromhex(superblock))


def slot_sha256(router: Router, which: str) -> dict[str, str]:
    """Return SHA-256 digests of slot ``which``'s boot and rootfs."""
    boot, root = (partition(number) for number in SLOT_PARTITIONS[which])
    size = (
        int(router.run(f"cat /sys/class/block/{boot.removeprefix('/dev/')}/size")) * 512
    )
    return {
        "boot": region_sha256(router, boot, 0, size),
        "system": region_sha256(router, root, 0, erofs_size(router, root)),
    }


def boot_area_sha256(router: Router) -> str:
    """Return comma-joined SHA-256 digests of MBR, SPL, and U-Boot."""
    return ",".join(
        region_sha256(router, BOOT_DEVICE, start, end) for start, end in BOOT_AREA
    )
