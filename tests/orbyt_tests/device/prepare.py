"""Prepare QEMU disk, firmware, DTB, and labgrid config from a build.

``emu-prepare`` converts a build's factory image and QEMU U-Boot binary
into an emulation directory matching the target board: an SD or eMMC raw
base image backed by per-run copy-on-write overlays, QEMU firmware, a
patched DTB carrying the board's ``compatible``, ``model``, and CPU
capacity properties, and a labgrid ``target.yaml``. Directories are
content-addressed by image, firmware, and board definition, while stale
or incomplete directories are pruned under an exclusive flock.
"""

import argparse
import contextlib
import fcntl
import hashlib
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

import yaml

from orbyt_tests.model import process
from orbyt_tests.model.boards import Board, load
from orbyt_tests.model.builds import read_manifest
from orbyt_tests.model.data import DataError, JSONObject, read_json, write_json
from orbyt_tests.model.image import gunzip_first_member
from orbyt_tests.model.outputs import (
    MANIFEST_FILE,
    SOURCE_FILE,
    EmulationSource,
    Manifest,
    sha256,
)
from orbyt_tests.sandbox.topology import ROUTER_ADDRESS, segments, taps

if TYPE_CHECKING:
    from collections.abc import Generator

FACTORY_IMAGE = "targets/*-factory.img.gz"
FIRMWARE = "u-boot-qemu.bin"
# Files written to an emulation directory.
DISK_FILE = "disk.raw"
OVERLAY_FILE = "overlay.qcow2"
FIRMWARE_FILE = "u-boot.bin"
DTB_FILE = "board.dtb"
TARGET_FILE = "target.yaml"
QEMU = "qemu-system-aarch64"
MACHINE = "virt,gic-version=3"
# QEMU block backend ID targeted by Emulator.throttled_writes().
BOOT_DISK_ID = "boot-disk"


@dataclass(frozen=True, slots=True)
class BootDisk:
    """QEMU SDHCI device type and power-of-two byte capacity."""

    device: str
    size: int


# Minimum SD card capacity for factory images and board-sized eMMC.
BOOT_DISKS = frozendict(
    {"sd": BootDisk("sd-card", 4 << 30), "emmc": BootDisk("emmc", 32 << 30)}
)


@dataclass(frozen=True, slots=True)
class Machine:
    """QEMU ``virt`` machine definition modeling ``board``."""

    board: Board

    def dump_dtb(self, output: Path, firmware: Path) -> None:
        """Dump QEMU's generated DTB for this machine and ``firmware``.

        Passing ``-bios`` is required because QEMU replaces PL061 GPIO
        with an ACPI ged event device when firmware is present.
        """
        emulator, cores = self.board.emulator, len(self.board.soc.cores)
        process.run(
            QEMU,
            *("-machine", f"{MACHINE},dumpdtb={output}"),
            *("-cpu", emulator.cpu, "-m", emulator.memory, "-smp", str(cores)),
            *("-bios", str(firmware)),
            "-nographic",
        )

    def description(self, directory: Path) -> JSONObject:
        """Return the labgrid target config booting ``directory``.

        Attaches the board's SD/eMMC boot disk on SDHCI, one ``virtio``
        NIC per board port in port order, an ``i6300esb`` watchdog, and
        a ``qemu-xhci`` controller for hot-plugged USB data disks.
        """
        emulator = self.board.emulator
        nics = [
            argument
            for index, (segment, tap) in enumerate(
                zip(segments(self.board), taps(self.board), strict=True)
            )
            for argument in (
                f"-netdev tap,id={segment},ifname={tap},script=no,downscript=no",
                (
                    f"-device virtio-net-pci,netdev={segment},"
                    f"mac=52:54:00:0a:00:{0x10 + index:02x}"
                ),
            )
        ]
        arguments = (
            f"-smp {len(self.board.soc.cores)}",
            f"-drive if=none,id=disk,format=qcow2,file={directory / OVERLAY_FILE}",
            "-device sdhci-pci",
            (
                f"-device {BOOT_DISKS[self.board.boot_disk].device}"
                f",id={BOOT_DISK_ID},drive=disk"
            ),
            *nics,
            "-device i6300esb",
            "-device qemu-xhci,id=xhci",
            "-action watchdog=reset",
        )
        return {
            "targets": {
                "main": {
                    "resources": {
                        "NetworkService": {
                            "address": ROUTER_ADDRESS,
                            "username": "root",
                        },
                    },
                    "drivers": {
                        "QEMUDriver": {
                            "qemu_bin": "qemu",
                            "machine": MACHINE,
                            "cpu": emulator.cpu,
                            "memory": emulator.memory,
                            "bios": "bios",
                            "dtb": "dtb",
                            "extra_args": " ".join(arguments),
                        },
                        # First boot generates Dropbear host keys under
                        # TCG before accepting the initial connection.
                        "SSHDriver": {"connection_timeout": 120.0},
                    },
                },
            },
            "images": {
                "bios": str(directory / FIRMWARE_FILE),
                "dtb": str(directory / DTB_FILE),
            },
            "tools": {"qemu": QEMU},
        }


@dataclass(frozen=True, slots=True)
class Build:
    """Verified build artifacts required to boot the emulator."""

    directory: Path
    board: Board
    image: Path
    firmware: Path

    @classmethod
    def read(cls, directory: Path) -> Self:
        """Locate and verify build files against ``manifest.json``."""
        images = sorted(directory.glob(FACTORY_IMAGE))
        if len(images) != 1:
            msg = f"expected one {FACTORY_IMAGE} in {directory}, found {len(images)}"
            raise SystemExit(msg)
        manifest = read_manifest(directory)
        build = cls(directory, load(manifest.board), images[0], directory / FIRMWARE)
        for path in (build.image, build.firmware):
            name = path.relative_to(directory).as_posix()
            if sha256(path) != manifest.files.get(name):
                msg = f"{name} does not match {directory / MANIFEST_FILE}"
                raise SystemExit(msg)
        return build


def _make(build: Build, source: EmulationSource, directory: Path) -> None:
    """Write disk image, firmware, DTB, and source metadata."""
    disk_file, disk = directory / DISK_FILE, BOOT_DISKS[build.board.boot_disk]
    with build.image.open("rb") as image, disk_file.open("wb") as target:
        gunzip_first_member(image, target)
    if disk_file.stat().st_size > disk.size:
        msg = f"{build.image.name} is larger than a {disk.size >> 30} GiB {disk.device}"
        raise SystemExit(msg)
    os.truncate(disk_file, disk.size)
    shutil.copyfile(build.firmware, directory / FIRMWARE_FILE)

    dtb = directory / DTB_FILE
    Machine(build.board).dump_dtb(dtb, directory / FIRMWARE_FILE)
    process.run(
        "fdtput", "-t", "s", str(dtb), "/", "compatible", build.board.board_name
    )
    process.run("fdtput", "-t", "s", str(dtb), "/", "model", build.board.model)
    # Stamp per-core capacity-dmips-mhz so the asymmetric CPU topology
    # matches the physical SoC.
    cpus = sorted(
        (
            node
            for node in process.run("fdtget", "-l", str(dtb), "/cpus").split()
            if "@" in node
        ),
        key=lambda node: int(node.partition("@")[2], 16),
    )
    for node, capacity in zip(cpus, build.board.soc.cores, strict=True):
        process.run(
            "fdtput",
            "-t",
            "u",
            str(dtb),
            f"/cpus/{node}",
            "capacity-dmips-mhz",
            str(capacity),
        )
    write_json(directory / SOURCE_FILE, source)


def prepare(build: Build, root: Path) -> Path:
    """Build or reuse the emulation directory for ``build``."""
    source = EmulationSource(
        build=build.directory,
        board=build.board.id,
        image=build.image,
        image_sha256=sha256(build.image),
        firmware=build.firmware,
        firmware_sha256=sha256(build.firmware),
    )
    identity = (
        f"{source.image_sha256} {source.firmware_sha256}"
        f" {build.board.model_dump_json()}"
    )
    directory = root / hashlib.sha256(identity.encode()).hexdigest()[:16]
    if not directory.is_dir():
        with tempfile.TemporaryDirectory(dir=root) as scratch:
            made = Path(scratch) / directory.name
            made.mkdir()
            _make(build, source, made)
            made.rename(directory)
    description = Machine(build.board).description(directory)
    staged = directory / f".{TARGET_FILE}.new"
    staged.write_text(yaml.safe_dump(description, sort_keys=False), encoding="utf-8")
    staged.replace(directory / TARGET_FILE)
    return directory


def _is_current(record: Path) -> bool:
    """Return whether an emulator directory's build still has its files.

    The build is the one the directory was made from.

    A record or a manifest that no longer reads as one names a build
    that changed.
    """
    try:
        source = read_json(record, EmulationSource)
        files = read_json(source.build / MANIFEST_FILE, Manifest).files
    except FileNotFoundError, DataError:
        return False
    return all(
        files.get(path.relative_to(source.build).as_posix()) == digest
        for path, digest in (
            (source.image, source.image_sha256),
            (source.firmware, source.firmware_sha256),
        )
    )


def prune(root: Path) -> None:
    """Remove the emulator directories of changed or gone builds.

    What an interrupted preparation left, which has no record, goes too.
    """
    for directory in root.iterdir():
        if not _is_current(directory / SOURCE_FILE):
            shutil.rmtree(directory)


@contextlib.contextmanager
def _alone(root: Path) -> Generator[None]:
    """Keep other preparations out of ``root`` inside the block.

    What it holds without a record is then left over, not being made.
    """
    root.mkdir(parents=True, exist_ok=True)
    held = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield
    finally:
        os.close(held)


def main(argv: list[str] | None = None) -> int:
    """emu-prepare: print the emulator directory for a build."""
    parser = argparse.ArgumentParser(prog="emu-prepare", description=main.__doc__)
    parser.add_argument("build", type=Path, help="the output directory of a build")
    parser.add_argument(
        "root", type=Path, help="directory that holds prepared emulators"
    )
    args = parser.parse_args(argv)
    with _alone(args.root):
        prune(args.root)
        directory = prepare(Build.read(args.build), args.root)
    sys.stdout.write(f"{directory}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
