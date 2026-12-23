"""The build tree's functions (scripts/lib/tree.sh)."""

import os
from pathlib import Path
from typing import TYPE_CHECKING

from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    import subprocess


def _missing_lines(tmp_path: Path, wanted: str, actual: str) -> list[str]:
    """Return what missing_config_lines finds missing from ``actual``.

    It looks for the lines of ``wanted``.
    """
    (tmp_path / "wanted").write_text(wanted, encoding="utf-8")
    (tmp_path / "actual").write_text(actual, encoding="utf-8")
    result = library(
        "tree", 'missing_config_lines "$1" "$2"', "wanted", "actual", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    return [line.strip() for line in result.stdout.splitlines()]


def test_every_seed_line_is_checked(tmp_path: Path) -> None:
    # Packages' symbols hold "-", "." and "+": each such line the
    # configuration lacks, or holds with another value, is named like
    # any other.
    wanted = """\
# The seed's comments are no options.
CONFIG_TARGET_rockchip=y
# CONFIG_PACKAGE_openwrt-keyring is not set
CONFIG_PACKAGE_kmod-nf-conntrack6=m
CONFIG_PACKAGE_libstdcpp6.x+=y
CONFIG_PACKAGE_orbyt-keyring=y
"""
    actual = """\
CONFIG_TARGET_rockchip=y
CONFIG_PACKAGE_openwrt-keyring=y
CONFIG_PACKAGE_orbyt-keyring=y
"""
    assert _missing_lines(tmp_path, wanted, actual) == [
        "# CONFIG_PACKAGE_openwrt-keyring is not set",
        "CONFIG_PACKAGE_kmod-nf-conntrack6=m",
        "CONFIG_PACKAGE_libstdcpp6.x+=y",
    ]


# An output directory's apks, and whether each is stale: of packages the
# configuration builds, with and without an ABI version and a release,
# a library's whose name ends in a digit, its ABI version after a dash;
# the kernel's, which is in neither file; and two left by earlier
# builds, a kmod no longer selected and a library under its earlier ABI
# version.
APKS = frozendict(
    {
        "targets/packages/kernel-6.18.55~6fcccb57-r1.apk": False,
        "targets/packages/kmod-dummy-6.18.55-r1.apk": False,
        "targets/packages/kmod-gone-6.18.52-r1.apk": True,
        "packages/base/libjson-c5-0.19-r3.apk": False,
        "packages/base/libjson-c4-0.18-r1.apk": True,
        "packages/base/libsqlite3-0-3.50.4-r1.apk": False,
        "packages/base/resolveip-2.apk": False,
        "packages/luci/luci-i18n-base-zh-cn-26.297.60563~4bfd110.apk": False,
    }
)
SELECTED = """\
CONFIG_PACKAGE_kmod-dummy=m
# CONFIG_PACKAGE_kmod-gone is not set
CONFIG_PACKAGE_libjson-c=y
CONFIG_PACKAGE_libsqlite3=y
CONFIG_PACKAGE_luci-i18n-base-zh-cn=y
CONFIG_PACKAGE_resolveip=y
"""
PACKAGEINFO = """\
Source-Makefile: package/kernel/linux/Makefile

Package: kmod-dummy
Version: <LINUX_VERSION>-r
@@

Package: kmod-gone
Version: <LINUX_VERSION>-r
@@

Source-Makefile: package/libs/libjson-c/Makefile

Package: libjson-c
Version: 0.19-r3
ABI-Version: 5
@@

Source-Makefile: feeds/packages/libs/sqlite3/Makefile

Package: libsqlite3
Version: 3.50.4-r1
ABI-Version: 0
@@

Source-Makefile: package/network/utils/resolveip/Makefile

Package: resolveip
Version: 2
@@

Source-Makefile: feeds/luci/modules/luci-base/Makefile

Package: luci-i18n-base-zh-cn
Version: 26.297.60563~4bfd110
@@
"""


def _stale(tmp_path: Path, apks: list[str]) -> subprocess.CompletedProcess[str]:
    """Return what stale_packages finds among ``apks``.

    The output directory is under ``tmp_path``.
    """
    (tmp_path / "config").write_text(SELECTED, encoding="utf-8")
    (tmp_path / "packageinfo").write_text(PACKAGEINFO, encoding="utf-8")
    for apk in apks:
        (tmp_path / "bin" / apk).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "bin" / apk).touch()
    return library(
        "tree", 'stale_packages "$@"', "bin", "config", "packageinfo", cwd=tmp_path
    )


def test_the_packages_the_configuration_no_longer_builds_are_stale(
    tmp_path: Path,
) -> None:
    result = _stale(tmp_path, list(APKS))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == sorted(
        f"bin/{apk}" for apk, stale in APKS.items() if stale
    )


def test_an_apk_without_a_version_fails(tmp_path: Path) -> None:
    result = _stale(tmp_path, ["packages/base/odd.apk"])
    assert result.returncode != 0
    assert "cannot tell the package of bin/packages/base/odd.apk" in result.stderr


def test_an_output_directory_not_made_yet_holds_no_stale_package(
    tmp_path: Path,
) -> None:
    result = library(
        "tree", 'stale_packages "$@"', "bin", "config", "packageinfo", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def _failed_builds(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Return what failed_builds says of the logs under ``tmp_path``."""
    return library("tree", 'failed_builds "$@"', "logs", cwd=tmp_path)


def _log(tmp_path: Path, name: str, lines: int) -> None:
    """Write a build log of ``lines`` numbered lines under logs/."""
    log = tmp_path / "logs" / name
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        "".join(f"{name} {n}\n" for n in range(1, lines + 1)), encoding="utf-8"
    )


def test_a_failed_build_shows_the_end_of_its_logs(tmp_path: Path) -> None:
    failed = "package/feeds/orbyt/dashboard"
    variant = "package/feeds/orbyt/proxy"
    _log(tmp_path, f"{failed}/compile.txt", 60)
    _log(tmp_path, f"{failed}/check-compile.txt", 3)
    _log(tmp_path, f"{variant}/full/compile.txt", 2)
    _log(tmp_path, "package/feeds/orbyt/built/compile.txt", 2)
    (tmp_path / "logs" / "package" / "error.txt").write_text(
        f"    ERROR: {failed} failed to build.\n"
        f"    ERROR: {variant} failed to build (build variant: full).\n"
        f"    ERROR: {failed} failed to build.\n",
        encoding="utf-8",
    )
    result = _failed_builds(tmp_path)
    assert result.returncode == 0, result.stderr
    shown = result.stderr.splitlines()
    assert shown[0] == f"==> the end of {failed}/compile.txt"
    assert shown[1:51] == [f"  {failed}/compile.txt {n}" for n in range(11, 61)]
    assert shown[51:] == [
        f"==> the end of {variant}/full/compile.txt",
        *(f"  {variant}/full/compile.txt {n}" for n in (1, 2)),
    ]


def test_a_build_that_failed_nothing_shows_no_log(tmp_path: Path) -> None:
    _log(tmp_path, "package/feeds/orbyt/built/compile.txt", 2)
    result = _failed_builds(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def _tree(command: str, *args: str) -> None:
    """Run ``command`` with the tree module loaded.

    Its arguments are ``args``.
    """
    result = library("tree", command, *args)
    assert result.returncode == 0, result.stderr


OLD = 1_700_000_000


def test_an_unchanged_link_keeps_its_time(tmp_path: Path) -> None:
    link = tmp_path / "link"
    _tree('symlink "$1" "$2"', "target", str(link))
    os.utime(link, (OLD, OLD), follow_symlinks=False)
    _tree('symlink "$1" "$2"', "target", str(link))
    assert link.lstat().st_mtime == OLD
    _tree('symlink "$1" "$2"', "other", str(link))
    assert link.readlink() == Path("other")


def test_an_unchanged_file_keeps_its_time(tmp_path: Path) -> None:
    file = tmp_path / "file"
    file.write_text("same\n", encoding="utf-8")
    os.utime(file, (OLD, OLD))
    _tree('printf "same\\n" | update_file "$1"', str(file))
    assert file.stat().st_mtime == OLD
    _tree('printf "other\\n" | update_file "$1"', str(file))
    assert file.read_text(encoding="utf-8") == "other\n"
    assert file.stat().st_mtime > OLD
    assert sorted(path.name for path in tmp_path.iterdir()) == ["file"]


def test_an_unchanged_configuration_keeps_its_time(tmp_path: Path) -> None:
    # A stand-in tree whose defconfig keeps the seed as the
    # configuration.
    tree = tmp_path / "openwrt"
    (tree / "tmp").mkdir(parents=True)
    (tree / "Makefile").write_text("defconfig:\n\t@:\n", encoding="utf-8")
    config = tree / ".config"
    seed = tmp_path / "seed"

    def configure(text: str) -> float:
        seed.write_text(text, encoding="utf-8")
        _tree('configure_tree "$1" "$2"', str(tree), str(seed))
        return config.stat().st_mtime

    board = 'CONFIG_BUILD_SUFFIX="r4s"\nCONFIG_X=y\n'
    configure(board)
    # The build directories were configured with it long ago.
    for path in (config, tree / "tmp" / "orbyt-config-r4s"):
        os.utime(path, (OLD, OLD))
    assert configure("CONFIG_X=y\n") > OLD
    assert configure(board) == OLD
    assert configure(board.replace("=y", "=n")) > OLD
    assert configure(board) > OLD


def test_a_makefile_value_is_its_directory_s(tmp_path: Path) -> None:
    package = tmp_path / "package" / "ucode"
    package.mkdir(parents=True)
    (package / "Makefile").write_text(
        "TARGET_CFLAGS = -O3 -mcpu=$(notdir $(TOPDIR))\nval.%:\n\t@echo $($*)\n",
        encoding="utf-8",
    )

    def value(variable: str, directory: str) -> subprocess.CompletedProcess[str]:
        command = 'makefile_value "$@"'
        return library("tree", command, str(tmp_path), variable, directory)

    result = value("TARGET_CFLAGS", "package/ucode")
    assert (result.returncode, result.stdout) == (0, f"-O3 -mcpu={tmp_path.name}\n")
    result = value("TARGET_LDFLAGS", "package/ucode")
    assert result.returncode != 0
    assert "package/ucode sets no TARGET_LDFLAGS" in result.stderr
    result = value("TARGET_CFLAGS", "package/honk")
    assert result.returncode != 0
    assert "no makefile in " in result.stderr


def test_outputs_an_earlier_build_left_are_cleared(tmp_path: Path) -> None:
    # A stand-in tree: its images, a package it still builds and one it
    # no longer does.
    tree = tmp_path / "openwrt"
    images = tree / "bin" / "targets" / "rockchip"
    (tree / "tmp").mkdir(parents=True)
    (tree / "Makefile").write_text(
        "OUTPUT_DIR = $(TOPDIR)/bin\n"
        "BIN_DIR = $(TOPDIR)/bin/targets/rockchip\n"
        "val.%:\n\t@echo $($*)\n",
        encoding="utf-8",
    )
    (tree / ".config").write_text(SELECTED, encoding="utf-8")
    (tree / "tmp" / ".packageinfo").write_text(PACKAGEINFO, encoding="utf-8")
    kept = tree / "bin" / "packages" / "base" / "resolveip-2.apk"
    stale = tree / "bin" / "packages" / "base" / "libjson-c4-0.18-r1.apk"
    kmod = images / "packages" / "kmod-dummy-6.18.55-r1.apk"
    image = images / "factory.img.gz"
    for output in (kept, stale, kmod, image):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.touch()
    result = library("tree", 'clear_outputs "$1"', str(tree))
    assert result.returncode == 0, result.stderr
    left = {path for path in (tree / "bin").rglob("*") if path.is_file()}
    assert left == {kept, kmod}
    assert stale.name in result.stderr
