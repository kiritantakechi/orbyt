"""firmware/base-system: what the image's base system provides.

LAN address, LuCI, shells, zram and what the image leaves out.
"""

import re
from http import HTTPStatus
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.model.image import DEFAULT_HOSTNAME
from orbyt_tests.sandbox.net import ROUTER_ADDRESS
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router

CAPABILITY = "firmware/base-system"
EXCLUDED_PACKAGES = (
    "urngd",
    "opkg",
    "shortcut-fe",
    "natflow",
    "lrng",
    "libpcre",
    "upx",
    "nginx",
    "uwsgi",
)
# The interfaces an LRNG kernel adds, and the standard one beside them.
LRNG_INTERFACES = ("/proc/lrng_type", "/proc/sys/kernel/random/lrng_type")
RANDOM_CONTROL = "/proc/sys/kernel/random/boot_id"
# Where the image keeps executables and libraries, and the mark of one
# UPX packed.
EXECUTABLE_DIRS = ("bin", "sbin", "usr/bin", "usr/sbin", "lib", "usr/lib")
UPX_MAGIC = b"UPX!"
# Every ucode file of the root filesystem compiled by the image's ucode,
# as ucode loads it: a template (*.ut, fw4's templates, a file that
# starts with a template block or whose interpreter line asks for one)
# as a template, a module (an export at its top level) as a module, any
# other *.uc file and every executable whose interpreter line names
# ucode as a script. Only the first line of an executable is read:
# reading them whole takes minutes under emulation. A line per file: "ok
# <path>", or "failed <path>: <the error>".
UCODE_CHECK = r"""
{
    find / -xdev -type f \( -name '*.uc' -o -name '*.ut' \)
    find / -xdev -type f -perm -u+x \
        -exec awk 'FNR == 1 { if (/^#!.*ucode/) print FILENAME; nextfile }' {} +
} | sort -u | while read -r file; do
    compile=-c mode=-R
    case "$file" in */templates/*.uc | *.ut) mode=-T ;; esac
    case "$(head -n 1 "$file")" in '{%'* | '#!'*ucode*-T*) mode=-T ;; esac
    [ "$mode" = -R ] && grep -q '^export ' "$file" && compile=-cmodule
    if error=$(ucode "$compile" "$mode" -o /dev/null "$file" 2>&1); then
        echo "ok $file"
    else
        echo "failed $file: $(echo "$error" | head -n 1)"
    fi
done
"""
# One file of each kind, so that a check that finds no files fails: a
# template, one that starts with a template block, a module and a script
# by its interpreter line.
UCODE_KINDS = frozenset(
    {
        "/usr/share/firewall4/templates/ruleset.uc",
        "/usr/share/ucode/node-exporter/metrics.uc",
        "/usr/share/ucode/orbyt/ab.uc",
        "/usr/libexec/orbyt-sync/fetch",
    }
)


def _report(output: str) -> str:
    """Return the value of the ``@@ <value>`` line a script echoed."""
    match = re.search(r"^@@ (.*?)\s*$", output, re.MULTILINE)
    assert match is not None, output
    return str(match.group(1))


def _installed(router: Router, *names: str) -> set[str]:
    """Return which of ``names`` are installed.

    A name also counts as installed as ``<name>-*`` or ``kmod-<name>``.
    """
    installed = router.run("apk info").split()
    return {
        package
        for package in installed
        for name in names
        if package in {name, f"kmod-{name}"} or package.startswith(f"{name}-")
    }


@spec(CAPABILITY, "Default LAN address", "Fresh install")
def test_default_lan_address(router: Router) -> None:
    assert f"inet {ROUTER_ADDRESS}/24 " in router.run("ip -4 addr show dev br-lan")


@spec(CAPABILITY, "Default LAN address", "Enter failsafe mode")
def test_failsafe_address(router: Router) -> None:
    router.reboot_into_failsafe()
    assert router.returncode("[ -e /tmp/.failsafe ]") == 0
    assert f"inet {ROUTER_ADDRESS}/" in router.run("ip -4 addr")


@spec(CAPABILITY, "Default LAN address", "Config-preserving upgrade")
def test_upgrade_keeps_the_lan_address(router: Router, upgrade_image: Path) -> None:
    router.run("uci set network.lan.ipaddr=10.0.0.3/24 && uci commit network")
    # The zram defaults are only filled in while unset (uci-defaults),
    # so an administrator's value survives the upgrade as well.
    router.run("uci set system.@system[0].zram_size_mb=512 && uci commit system")
    previous_boot = router.boot_id()
    router.start_upgrade(upgrade_image)
    with router.moved_to("10.0.0.3"):
        router.wait_rebooted(previous_boot)
        assert router.run("uci get network.lan.ipaddr") == "10.0.0.3/24"
        assert "inet 10.0.0.3/24 " in router.run("ip -4 addr show dev br-lan")
        assert router.run("uci get system.@system[0].zram_size_mb") == "512"


@spec(CAPABILITY, "The image's name", "A fresh install's name")
def test_a_fresh_install_is_named_orbyt(router: Router) -> None:
    assert router.run("uci get system.@system[0].hostname") == DEFAULT_HOSTNAME
    assert router.run("cat /proc/sys/kernel/hostname") == DEFAULT_HOSTNAME
    # The SMB server's description, which Windows shows by the share.
    assert router.run("uci get ksmbd.@globals[0].description") == "Orbyt"
    assert 'NAME="Orbyt"' in router.run("cat /etc/os-release").splitlines()
    assert "DISTRIB_ID='Orbyt'" in router.run("cat /etc/openwrt_release").splitlines()
    assert "Orbyt" in router.run("cat /etc/banner")
    assert "OpenWrt" not in router.run("cat /etc/banner")


@spec(CAPABILITY, "Web management interface", "Open the management interface")
def test_luci_in_simplified_chinese(router: Router) -> None:
    # LuCI keeps lang 'auto' and follows the browser; without a session
    # it answers with its login page and 403 (login required).
    status, page = router.http(
        "/cgi-bin/luci/", headers={"Accept-Language": "zh-CN,zh;q=0.9"}
    )
    assert status in {HTTPStatus.OK, HTTPStatus.FORBIDDEN}
    assert "/luci-static/" in page
    assert re.search(r'<html[^>]*\blang="zh-(cn|hans)"', page, re.IGNORECASE), page[
        :300
    ]
    assert "uhttpd" in router.run("ss -Hltnp 'sport = :80'")


@spec(CAPABILITY, "Web management interface", "No nginx or uwsgi")
def test_no_nginx_or_uwsgi(router: Router) -> None:
    assert _installed(router, "nginx", "uwsgi") == set()


@spec(CAPABILITY, "Interactive shell", "Interactive SSH login")
def test_interactive_login_is_zsh_with_plugins(router: Router) -> None:
    output = router.login(
        'echo "@@ $(readlink /proc/$$/exe) '
        '${+functions[_zsh_autosuggest_start]} ${+functions[_zsh_highlight]}"\nexit\n'
    )
    assert _report(output) == "/usr/bin/zsh 1 1"


@spec(CAPABILITY, "Interactive shell", "Non-interactive command")
def test_remote_command_runs_in_ash(router: Router) -> None:
    assert router.run("readlink /proc/$$/exe") == "/bin/busybox"
    assert router.run('echo "${ZSH_VERSION:-none}"') == "none"


@spec(CAPABILITY, "Interactive shell", "zsh unavailable")
def test_login_stays_in_ash_without_zsh(router: Router) -> None:
    router.run("chmod -x /usr/bin/zsh")
    try:
        output = router.login('echo "@@ $(readlink /proc/$$/exe)"\nexit\n')
    finally:
        router.run("chmod +x /usr/bin/zsh")
    assert _report(output) == "/bin/busybox"


@spec(CAPABILITY, "Interactive shell", "Enter bash manually")
def test_bash_login_stays_in_bash(router: Router) -> None:
    output = router.login('bash -l\necho "@@ $(readlink /proc/$$/exe)"\nexit\nexit\n')
    assert _report(output) == "/bin/bash"


@spec(CAPABILITY, "Compressed memory swap", "Check swap device")
def test_zram_swap(router: Router) -> None:
    swaps = router.run("cat /proc/swaps")
    assert re.search(r"^/dev/zram0\s+partition\s+1048572\s", swaps, re.MULTILINE), swaps
    assert "[zstd]" in router.run("cat /sys/block/zram0/comp_algorithm")


@spec(CAPABILITY, "No preset password", "Check shadow file")
def test_no_preset_root_password(router: Router) -> None:
    # /rom holds the image as shipped, whatever the administrator set
    # since.
    assert router.run("awk -F: '$1 == \"root\" { print $2 }' /rom/etc/shadow") == ""


@spec(CAPABILITY, "Excluded components", "Check installed packages and executables")
def test_excluded_components(
    router: Router, emulation_dir: Path, tmp_path: Path
) -> None:
    assert _installed(router, *EXCLUDED_PACKAGES) == set()
    # Each of LRNG's interfaces on its own; the standard one beside them
    # is there.
    assert router.returncode(f"[ -e {RANDOM_CONTROL} ]") == 0
    for interface in LRNG_INTERFACES:
        assert router.returncode(f"[ -e {interface} ]") != 0, interface
    # The image's executables and libraries, read from its root
    # filesystem here: grepping them on the emulated router outlasts any
    # timeout under TCG.
    root = extract_root(emulation_dir / "disk.raw", tmp_path / "root")
    packed = [
        str(path.relative_to(root))
        for directory in EXECUTABLE_DIRS
        for path in (root / directory).rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.stat().st_mode & 0o100
        and UPX_MAGIC in path.read_bytes()
    ]
    assert packed == []
    # Nothing keeps opkg's directory: the firmware keys are usign's
    # (/etc/usign/keys).
    assert not (root / "etc" / "opkg").exists()


@spec(
    CAPABILITY, "The image's ucode programs compile", "Compile the image's ucode files"
)
def test_every_ucode_file_compiles(router: Router) -> None:
    results = router.run(UCODE_CHECK, timeout=300).splitlines()
    failed = [line for line in results if not line.startswith("ok ")]
    assert not failed, "\n".join(failed)
    assert {line.removeprefix("ok ") for line in results} >= UCODE_KINDS
