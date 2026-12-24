"""Unit tests of orbyt_tests.device.prepare (board-model D7).

The module is the machine standing in for each board.
"""

import gzip
import shlex
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.prepare import BOOT_DISKS, Build, Machine, prepare, prune
from orbyt_tests.model.boards import Board, load_all
from orbyt_tests.model.data import write_json
from orbyt_tests.model.outputs import (
    MANIFEST_FILE,
    SOURCE_FILE,
    EmulationSource,
    Manifest,
    sha256,
)
from orbyt_tests.model.repository import TESTS_DIR
from orbyt_tests.sandbox.topology import segments, taps

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

MANIFEST = TESTS_DIR / "fixtures" / "manifest.json"


def _options(driver: JSONObject, name: str) -> list[dict[str, str]]:
    """Return the values of a QEMU option in the driver's arguments.

    Each value is a key=value map. A value's first item, a device or
    backend type, is under ``type``.
    """
    arguments = shlex.split(driver["extra_args"])
    return [
        {"type": kind, **dict(item.split("=", 1) for item in items)}
        for option, value in zip(arguments[::2], arguments[1::2], strict=True)
        if option == name
        for kind, *items in [value.split(",")]
    ]


@pytest.mark.parametrize("board", load_all(), ids=lambda board: board.id)
def test_the_machine_follows_the_board(board: Board, tmp_path: Path) -> None:
    description = Machine(board).description(tmp_path)
    driver = description["targets"]["main"]["drivers"]["QEMUDriver"]
    assert (driver["cpu"], driver["memory"]) == (
        board.emulator.cpu,
        board.emulator.memory,
    )
    assert _options(driver, "-smp") == [{"type": str(len(board.soc.cores))}]
    devices = _options(driver, "-device")
    kinds = [device["type"] for device in devices]
    # The boot disk is the board's kind, on the SD host controller.
    assert {BOOT_DISKS[board.boot_disk].device, "sdhci-pci"} <= set(kinds)
    # One NIC per port, in the board's order, each on its segment's tap.
    netdevs = _options(driver, "-netdev")
    assert [(netdev["id"], netdev["ifname"]) for netdev in netdevs] == list(
        zip(segments(board), taps(board), strict=True)
    )
    nics = [device for device in devices if device["type"] == "virtio-net-pci"]
    assert [nic["netdev"] for nic in nics] == list(segments(board))
    assert len({nic["mac"] for nic in nics}) == len(board.ports)
    assert description["images"] == {
        "bios": str(tmp_path / "u-boot.bin"),
        "dtb": str(tmp_path / "board.dtb"),
    }
    # QEMU is given the firmware and a device tree: no kernel, initial
    # RAM disk or kernel command line of its own.
    assert {"kernel", "initrd", "rootfs", "boot_args"}.isdisjoint(driver)
    assert {"-kernel", "-initrd", "-append"}.isdisjoint(
        shlex.split(driver["extra_args"])
    )


@pytest.fixture
def build(tmp_path: Path) -> Build:
    """Return a build whose factory image is cut short."""
    directory = tmp_path / "build"
    directory.mkdir()
    image, firmware = directory / "factory.img.gz", directory / "u-boot.bin"
    image.write_bytes(gzip.compress(b"a disk")[:-1])
    firmware.write_bytes(b"U-Boot")
    recorded = Manifest.model_validate_json(MANIFEST.read_text(encoding="utf-8"))
    files = {path.name: sha256(path) for path in (image, firmware)}
    write_json(directory / MANIFEST_FILE, recorded.model_copy(update={"files": files}))
    return Build(directory, load_all()[0], image, firmware)


def test_a_failed_preparation_leaves_nothing(build: Build, tmp_path: Path) -> None:
    root = tmp_path / "emu"
    root.mkdir()
    with pytest.raises(ValueError, match="truncated gzip stream"):
        prepare(build, root)
    assert list(root.iterdir()) == []


def test_the_directories_of_builds_that_are_there_stay(
    build: Build, tmp_path: Path
) -> None:
    root = tmp_path / "emu"
    source = EmulationSource(
        build=build.directory,
        board=build.board.id,
        image=build.image,
        image_sha256=sha256(build.image),
        firmware=build.firmware,
        firmware_sha256=sha256(build.firmware),
    )
    # The build's own, one of a build that changed since, and what an
    # interrupted preparation left.
    for name, record in (
        ("current", source),
        ("changed", source.model_copy(update={"image_sha256": "0" * 64})),
        ("interrupted", None),
    ):
        (root / name).mkdir(parents=True)
        if record is not None:
            write_json(root / name / SOURCE_FILE, record)
    prune(root)
    assert [directory.name for directory in root.iterdir()] == ["current"]
