"""Facts the firmware must state in more than one place agree.

A value read at a different time, or in another language, is written
again where it is read; each copy is bound to its source here
(firmware-hygiene D5, D7).
"""

import base64
import hashlib
import json
import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.ab import BOOT_LIMIT
from orbyt_tests.model.builds import openwrt_tree
from orbyt_tests.model.image import SLOT_PARTITIONS
from orbyt_tests.model.repository import FEED_DIR, REPO_DIR

if TYPE_CHECKING:
    from pathlib import Path

AB = FEED_DIR / "utils" / "orbyt-ab" / "files"
AB_CONFIG = AB / "etc" / "config" / "orbyt-ab"
UBOOT = REPO_DIR / "uboot"
CONFIG = REPO_DIR / "config"
NIX = REPO_DIR / "nix"
IMAGES = (
    REPO_DIR
    / "patches"
    / "openwrt"
    / "0004-rockchip-A-B-factory-and-single-slot-upgrade-images.patch"
)
TOOLS = FEED_DIR / "utils"
PAGES = FEED_DIR / "luci" / "luci-app-orbyt" / "ucode" / "orbyt"
PROXY = TOOLS / "orbyt-daemons" / "files" / "orbyt-proxy"
PROXY_FUNCTIONS = PROXY / "lib" / "functions" / "orbyt-proxy.sh"
BACKENDS = REPO_DIR / "crates" / "orbyt-proxy" / "src" / "backend.rs"
PUSH = REPO_DIR / "scripts" / "config-push.d" / "push" / "services" / "proxy.uc"
RULE_SETS = REPO_DIR / "crates" / "orbyt-proxy" / "src" / "sing_box" / "rule_set.rs"
SING_BOX = FEED_DIR / "net" / "sing-box"
THEME = FEED_DIR / "luci" / "luci-theme-corona"


def _sri(digest: bytes) -> str:
    """Return a SHA-256 as Nix writes it."""
    return f"sha256-{base64.b64encode(digest).decode()}"


def _only(pattern: str, path: Path) -> str:
    """Return what ``pattern`` captures at its only match in a file."""
    (found,) = re.findall(pattern, path.read_text(encoding="utf-8"), re.MULTILINE)
    return str(found)


def _option(name: str) -> int:
    """Return a numeric option of orbyt-ab's shipped configuration."""
    found = re.search(
        rf"^\toption {name} '(\d+)'$",
        AB_CONFIG.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert found is not None, name
    return int(found[1])


def test_the_trial_deadline_falls_back_to_the_shipped_one() -> None:
    trial = (AB / "usr" / "sbin" / "orbyt-trial").read_text(encoding="utf-8")
    found = re.search(r"^const DEADLINE = (\d+);$", trial, re.MULTILINE)
    assert found is not None
    assert int(found[1]) == _option("deadline")


def test_the_health_check_falls_back_to_the_shipped_limits() -> None:
    check = (AB / "usr" / "sbin" / "orbyt-healthcheck").read_text(encoding="utf-8")
    constants = dict(re.findall(r"^const ([A-Z]+) = (\d+);$", check, re.MULTILINE))
    fallbacks = dict(
        re.findall(r"time_setting\('healthcheck', '(\w+)', ([A-Z]+)\)", check)
    )
    assert fallbacks.keys() == {"total", "interval", "timeout"}
    for name, constant in fallbacks.items():
        assert int(constants[constant]) == _option(name), name


def test_the_lan_s_broadcast_is_of_its_address() -> None:
    seed = (CONFIG / "system.seed").read_text(encoding="utf-8")
    # preinit's netmask is 255.255.255.0.
    prefixes = re.findall(
        r'^CONFIG_TARGET_PREINIT_(?:IP="(.+)\.\d+"|BROADCAST="(.+)\.255")$',
        seed,
        re.MULTILINE,
    )
    assert len(prefixes) == 2
    assert len({address or broadcast for address, broadcast in prefixes}) == 1


def test_the_slot_status_states_u_boot_s_boot_limit() -> None:
    status = (AB / "usr" / "sbin" / "orbyt-slot").read_text(encoding="utf-8")
    stated = re.search(r"^const BOOTLIMIT = (\d+);$", status, re.MULTILINE)
    built = re.search(
        r"^CONFIG_BOOTCOUNT_BOOTLIMIT=(\d+)$",
        (UBOOT / "orbyt-ab.config").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert stated is not None
    assert built is not None
    # The tests' own, too.
    assert int(stated[1]) == int(built[1]) == BOOT_LIMIT


def test_the_slots_partitions_agree() -> None:
    # U-Boot: slot b boots from 3 and 4, any other from 1 and 2.
    environment = (UBOOT / "orbyt-ab.env").read_text(encoding="utf-8")
    u_boot = re.search(
        r'test "\$\{boot_slot\}" = b; then\s+'
        r"setenv orbyt_bp (\d); setenv orbyt_rp (\d);\s+else\s+"
        r"setenv boot_slot a; setenv orbyt_bp (\d); setenv orbyt_rp (\d);",
        environment,
    )
    assert u_boot is not None
    b_boot, b_root, a_boot, a_root = map(int, u_boot.groups())
    assert {"a": (a_boot, a_root), "b": (b_boot, b_root)} == SLOT_PARTITIONS
    # The upgrade's shell: the same, slot by slot.
    shell = (AB / "lib" / "functions" / "orbyt-ab.sh").read_text(encoding="utf-8")
    cases = {
        which: (int(boot), int(root))
        for which, boot, root in re.findall(
            r"^\t\t(a|\*)\) echo (\d) (\d) ;;$", shell, re.MULTILINE
        )
    }
    assert {"a": cases["a"], "b": cases["*"]} == SLOT_PARTITIONS
    # The image: a boot and a root partition for slot A, then slot B.
    images = IMAGES.read_text(encoding="utf-8")
    sizes = re.findall(r'-p "\$\{(BOOT|ROOT)SIZE\}m"', images)
    assert sizes == ["BOOT", "ROOT", "BOOT", "ROOT"]
    assert "for slot in A B; do" in images
    assert [
        number for which in ("a", "b") for number in SLOT_PARTITIONS[which]
    ] == list(range(1, 5))


@pytest.mark.parametrize(
    ("page", "constant", "tool"),
    [
        ("disk", "DISK_LOCK", "orbyt-data"),
        ("pods", "PODS_LOCK", "orbyt-containers"),
        ("releases", "SYNC_LOCK", "orbyt-sync"),
        ("releases", "UPGRADE_LOCK", "orbyt-update"),
    ],
)
def test_a_page_reads_its_tool_s_own_lock(page: str, constant: str, tool: str) -> None:
    # The page asks a tool's lock whether the tool runs, or has run
    # since the boot: the file the tool itself takes.
    (script,) = TOOLS.glob(f"*/files/usr/sbin/{tool}")
    read = _only(rf"^const {constant} = '(\S+)';$", PAGES / f"{page}.uc")
    assert read == _only(r"^LOCK=(\S+)$", script)


def test_the_proxy_falls_back_to_the_shipped_backend() -> None:
    # Where the router's configuration names no backend, the init
    # scripts, the engine and the push take the one it ships with.
    shipped = _only(
        r"^\toption backend '(\S+)'$", PROXY / "etc" / "config" / "orbyt-proxy"
    )
    assert _only(r"\.backend \|\| echo (\S+)$", PROXY_FUNCTIONS) == shipped
    default = _only(r"const DEFAULT: Self = Self::(\w+);$", BACKENDS)
    assert _only(rf'^\s+Self::{default} => "([^/"]+)",$', BACKENDS) == shipped
    assert _only(r"^const BACKENDS = \[ '([^']+)',", PUSH) == shipped


def test_the_firewall_lets_in_what_sing_box_takes_of_the_lan_side() -> None:
    # sing-box's table redirects the connections of the devices the
    # proxy binds to the router: the firewall's rule names the devices.
    bound = _only(r'^ORBYT_PROXY_LAN="(.+)"$', PROXY_FUNCTIONS).split()
    let_in = _only(
        r"^iifname \{ (.+) \} .* ct status dnat accept$",
        SING_BOX / "files" / "fw4-input.nft",
    )
    assert re.findall(r'"([^"]+)"', let_in) == bound


def test_a_rule_set_starts_from_the_package_s_empty_one() -> None:
    # sing-box refuses a configuration whose rule-set names a first copy
    # that is not there.
    named = _only(r'^const EMPTY: &str = "(.+)";$', RULE_SETS)
    assert _only(r">\$\(1\)(/\S+[.]srs)$", SING_BOX / "Makefile") == named


@pytest.mark.build_tree
def test_ci_leaves_out_the_kmods_the_kernel_cannot_build() -> None:
    # A kmod whose symbol config/kernel.config leaves out has no module
    # to package: ci.seed excludes exactly those from "every kmod"
    # (firmware-hygiene D7).
    tree = openwrt_tree()
    left_out = set(
        re.findall(
            r"^# (CONFIG_\w+) is not set$",
            (CONFIG / "kernel.config").read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    )
    kmods = {}
    for definitions in (tree / "package" / "kernel" / "linux" / "modules").glob("*.mk"):
        text = definitions.read_text(encoding="utf-8").replace("\\\n", " ")
        for name, body in re.findall(
            r"^define KernelPackage/(\S+)\n(.*?)^endef", text, re.MULTILINE | re.DOTALL
        ):
            if found := re.search(r"^\s*KCONFIG:=(.*)$", body, re.MULTILINE):
                kmods[name] = set(re.findall(r"CONFIG_\w+", found[1]))
    unbuildable = {name for name, symbols in kmods.items() if symbols & left_out}
    excluded = set(
        re.findall(
            r"^# CONFIG_PACKAGE_kmod-(\S+) is not set$",
            (CONFIG / "ci.seed").read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    )
    assert unbuildable
    assert excluded == unbuildable


@pytest.mark.build_tree
def test_the_host_takes_openwrt_s_tools_as_the_tree_packages_them() -> None:
    # What signs an index reads it as what wrote it did, and the ucode
    # check compiles what the image runs (failure-paths D20).
    tools = json.loads((NIX / "openwrt-tools.json").read_text(encoding="utf-8"))
    for name, tool in tools.items():
        package = openwrt_tree() / tool["directory"]
        stated = dict(
            re.findall(
                r"^(PKG_\w+):=(.*)$",
                (package / "Makefile").read_text(encoding="utf-8"),
                re.MULTILINE,
            )
        )
        version = stated.get("PKG_VERSION", stated.get("PKG_SOURCE_DATE"))
        assert tool["version"] == version, name
        assert tool["revision"] == stated["PKG_SOURCE_VERSION"], name
        if "patches" in tool:
            archive = bytes.fromhex(stated["PKG_MIRROR_HASH"])
            assert tool["hash"] == _sri(archive), name
            assert tool["patches"] == {
                path.name: _sri(hashlib.sha256(path.read_bytes()).digest())
                for path in (package / "patches").iterdir()
            }, name


def test_the_theme_joins_every_part_of_its_styles() -> None:
    makefile = (THEME / "Makefile").read_text(encoding="utf-8")
    listed = re.search(r"^STYLES:=((?:.*\\\n)*.*)$", makefile, re.MULTILINE)
    assert listed is not None
    parts = listed[1].replace("\\\n", " ").split()
    assert sorted(parts) == sorted(
        path.stem for path in (THEME / "styles").glob("*.css")
    )


def test_the_crates_are_the_reviewed_ones() -> None:
    lock = (REPO_DIR / "crates" / "Cargo.lock").read_bytes()
    review = REPO_DIR / "docs" / "supply-chain" / "orbyt-daemons.md"
    reviewed = re.search(
        r"^Reviewed lockfile: .*sha256 `([0-9a-f]{64})`",
        review.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert reviewed is not None
    assert reviewed[1] == hashlib.sha256(lock).hexdigest(), (
        f"crates/Cargo.lock changed: repeat the checks of {review.name}"
    )
