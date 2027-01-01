"""orbyt-data: the USB disks it offers, from a sysfs of files."""

from typing import TYPE_CHECKING

from orbyt_tests.model import process
from orbyt_tests.model.fake_router import ROUTER_PATH, RouterFiles
from orbyt_tests.model.repository import FEED_DIR

if TYPE_CHECKING:
    from pathlib import Path

FILES = FEED_DIR / "utils/orbyt-data/files"
PROGRAM = "usr/sbin/orbyt-data"
LIBRARY = "lib/functions/orbyt-data.sh"
# A disk's sectors, of 512 bytes each, in a GiB.
GIB = 2 << 20


def _router(root: Path) -> RouterFiles:
    """Return a router with orbyt-data, and no disk yet."""
    router = RouterFiles(root)
    for name in (PROGRAM, LIBRARY):
        text = (FILES / name).read_text(encoding="utf-8")
        router.write(name, ROUTER_PATH.sub(f"{root}/", text))
    return router


def _plug(router: RouterFiles, name: str, bus: str, sectors: int, model: str) -> None:
    """Have the disk ``name`` on ``bus``, as its driver reports it."""
    device = f"sys/devices/{bus}/{name}"
    router.write(f"{device}/model", f"{model:<16}\n")
    router.write(f"sys/block/{name}/size", f"{sectors}\n")
    (router.root / f"sys/block/{name}/device").symlink_to(router.root / device)


def test_the_disks_offered_are_usb_disks_with_a_medium(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _plug(router, "sda", "platform/usb1", 8 * GIB, "Portable SSD")
    # A card reader's slot without a card, and a disk of another bus.
    _plug(router, "sdb", "platform/usb2", 0, "Card Reader")
    _plug(router, "sdc", "platform/ahci", 8 * GIB, "Internal SSD")
    said = process.run("sh", router.root / PROGRAM, "disks")
    assert said == "/dev/sda\t8 GiB\tPortable SSD\t-\n"
