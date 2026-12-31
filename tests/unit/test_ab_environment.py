"""Where the U-Boot environment is, as preinit writes it down.

Runs ``81_orbyt_ab_environment`` with stand-ins for ucode and for
base-files' functions, and its paths below a directory of the test's.
"""

import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.repository import FEED_DIR
from orbyt_tests.model.shell import clean_environment

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = (
    FEED_DIR / "utils/orbyt-ab/files/lib/preinit" / "81_orbyt_ab_environment"
).read_text(encoding="utf-8")
# The paths of the router's that lead below the test's directory.
ROUTER_PATH = re.compile(r"(?<=[\s>])/(?=etc/|lib/|dev/kmsg)")
CONFIG = "etc/fw_env.config"
COPIES = "0x3F8000 0x8000\n0x400000 0x8000\n"
PLACES = "/dev/mmcblk1 0x3F8000 0x8000\n/dev/mmcblk1 0x400000 0x8000\n"
STALE = "/dev/mmcblk0 0x3F8000 0x8000\n"
# The hook run at once, and a boot disk found while DISK names it.
FUNCTIONS = 'boot_hook_add() { "$2"; }\n'
COMMON = """\
export_bootdevice() { [ -n "${DISK}" ]; }
export_partdevice() { eval "$1=\\${DISK}"; }
ucode() { printf %s "${COPIES}"; }
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Return a router's root whose configuration is another disk's."""
    for name, text in {
        CONFIG: STALE,
        "lib/functions.sh": "",
        "lib/upgrade/common.sh": COMMON,
        "dev/kmsg": "",
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def _boot(root: Path, *, copies: str = COPIES, disk: str = "mmcblk1") -> str:
    """Run the hook as preinit does; return what it said."""
    script = FUNCTIONS + ROUTER_PATH.sub(f"{root}/", SCRIPT)
    environment = clean_environment(COPIES=copies, DISK=disk)
    process.result("sh", "-c", script, env=environment)
    return (root / "dev/kmsg").read_text(encoding="utf-8")


def test_a_boot_names_the_places_of_its_own_disk(root: Path) -> None:
    assert _boot(root) == ""
    assert (root / CONFIG).read_text(encoding="utf-8") == PLACES
    assert _boot(root) == ""
    assert (root / CONFIG).read_text(encoding="utf-8") == PLACES


@pytest.mark.parametrize(
    ("copies", "disk", "said"),
    [
        ("", "mmcblk1", "the bootloader names no environment"),
        (COPIES, "", "the boot disk, which holds the U-Boot environment, is not"),
    ],
    ids=["no ranges", "no disk"],
)
def test_places_that_are_not_known_leave_none(
    root: Path, copies: str, disk: str, said: str
) -> None:
    assert said in _boot(root, copies=copies, disk=disk)
    assert not (root / CONFIG).exists()


def test_places_that_cannot_be_written_leave_none(root: Path) -> None:
    (root / f"{CONFIG}.new").mkdir()
    assert "cannot be written" in _boot(root)
    assert not (root / CONFIG).exists()
