"""firmware/kernel: what the kernel is built with.

Version, BTF, BPF and cgroup v2, built-in filesystems, BBRv3 beside
BBRv1, vermagic, hardening, KASLR, Landlock and Yama.
"""

import re
import subprocess
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.ab import BOOT_DEVICE
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.outputs import KMODS_INDEX
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board

CAPABILITY = "firmware/kernel"
KERNEL_SOURCE = "BBRv3 and conntrack's counts are the only kernel source changes"
PATCHES = REPO_DIR / "patches" / "openwrt"
KERNEL_PATCH_DIR = re.compile(
    r"^target/linux/[^/]+/(patches|hack|pending|backport)-[0-9.]+/"
)
# The BBRv3 set, and the fix of conntrack's counts.
OWN_KERNEL_PATCH = re.compile(
    r"^target/linux/generic/"
    r"(hack-[0-9.]+/960-bbr3-|pending-[0-9.]+/709-netfilter-ctnetlink-)"
)
# The sources of BBRv1, as mainline has it, and of BBRv3, which the
# BBRv3 set adds.
BBR_SOURCE = "net/ipv4/tcp_bbr.c"
BBR3_SOURCE = "net/ipv4/tcp_bbr3.c"
BPF_OBJECT = scratch("orbyt_pass.o")
# How long the router may take to connect to its own web server.
CONNECT_TIMEOUT = 30
# The smallest tcx program: it hands every packet on (TCX_NEXT). libbpf
# derives the program and attach type from the section name.
TCX_SOURCE = """\
__attribute__((section("tcx/ingress"), used)) int orbyt_pass(void *ctx) { return -1; }
char LICENSE[] __attribute__((section("license"), used)) = "GPL";
"""
# The kernel's hardening options (hardening-baseline D1), as its
# configuration sets them.
HARDENING = (
    "CONFIG_STACKPROTECTOR_STRONG=y",
    "CONFIG_SHADOW_CALL_STACK=y",
    "CONFIG_RANDOMIZE_KSTACK_OFFSET_DEFAULT=y",
    "CONFIG_INIT_STACK_ALL_ZERO=y",
    "CONFIG_ZERO_CALL_USED_REGS=y",
    "CONFIG_RANDOM_KMALLOC_CACHES=y",
    "CONFIG_BUG_ON_DATA_CORRUPTION=y",
    "CONFIG_DEBUG_WX=y",
    "CONFIG_BPF_JIT_ALWAYS_ON=y",
    "CONFIG_SECURITY_DMESG_RESTRICT=y",
    "# CONFIG_LDISC_AUTOLOAD is not set",
    "CONFIG_PROC_MEM_NO_FORCE=y",
)
# What U-Boot needs to write KASLR's seed (fdt_chosen): an RNG driver,
# and neither option under which it leaves the device tree alone.
SEEDING = ("CONFIG_DM_RNG=y", "CONFIG_RNG_ROCKCHIP=y")
NOT_SEEDING = ("CONFIG_MEASURED_BOOT", "CONFIG_ARMV8_SEC_FIRMWARE_SUPPORT")
# The security modules the kernel starts: the capability module always,
# then CONFIG_LSM's.
SECURITY_MODULES = ("capability", "landlock", "yama")


@spec(CAPABILITY, "Kernel version follows upstream", "Check running kernel")
def test_running_kernel_is_the_packaged_one(router: Router) -> None:
    packaged = re.search(
        r"^kernel-(\d+\.\d+\.\d+)~", router.run("apk list -I kernel"), re.MULTILINE
    )
    assert packaged is not None
    assert router.run("uname -r") == packaged.group(1)


@spec(CAPABILITY, "Provide BTF", "Check BTF")
def test_btf_for_kernel_and_modules(router: Router) -> None:
    assert int(router.run("wc -c < /sys/kernel/btf/vmlinux")) > 0
    modules = router.run("cut -d' ' -f1 /proc/modules").split()
    assert modules
    missing = router.run(
        f"for m in {' '.join(modules)}; do [ -s /sys/kernel/btf/$m ] || echo $m; done"
    )
    assert missing == ""


@spec(CAPABILITY, "BPF and cgroup v2", "Check cgroup mounts")
def test_only_cgroup_v2_is_mounted(router: Router) -> None:
    mounts = [line.split() for line in router.run("cat /proc/mounts").splitlines()]
    assert ["/sys/fs/cgroup", "cgroup2"] in [fields[1:3] for fields in mounts]
    assert [fields for fields in mounts if fields[2] == "cgroup"] == []


@spec(CAPABILITY, "BPF and cgroup v2", "Load a tcx program")
def test_tcx_program_attaches(router: Router, tmp_path: Path) -> None:
    program = tmp_path / "orbyt_pass.o"
    subprocess.run(
        [
            "clang",
            "--target=bpf",
            "-O2",
            "-g",
            "-c",
            "-x",
            "c",
            "-",
            "-o",
            str(program),
        ],
        input=TCX_SOURCE,
        encoding="utf-8",
        check=True,
    )
    router.put(program, BPF_OBJECT)
    router.run("mountpoint -q /sys/fs/bpf || mount -t bpf bpf /sys/fs/bpf")
    router.run(f"bpftool prog load {BPF_OBJECT} /sys/fs/bpf/orbyt_pass")
    try:
        router.run(
            "bpftool net attach tcx_ingress pinned /sys/fs/bpf/orbyt_pass dev br-lan"
        )
        listing = router.run("bpftool net show dev br-lan")
        assert re.search(r"tcx/ingress\s+orbyt_pass\b", listing), listing
    finally:
        router.returncode("bpftool net detach tcx_ingress dev br-lan")
        router.run("rm -f /sys/fs/bpf/orbyt_pass")


@spec(
    CAPABILITY, "Root and overlay filesystems built in", "Boot without loading modules"
)
def test_filesystems_are_built_in(router: Router) -> None:
    filesystems = router.run("cat /proc/filesystems").split()
    modules = router.run("cut -d' ' -f1 /proc/modules").split()
    for filesystem in ("erofs", "f2fs"):
        assert filesystem in filesystems
        assert filesystem not in modules
    mounts = [line.split()[1:3] for line in router.run("cat /proc/mounts").splitlines()]
    assert ["/rom", "erofs"] in mounts
    assert ["/overlay", "f2fs"] in mounts


@spec(
    CAPABILITY,
    "Same kernel boots in the emulator",
    "Shipped kernel boots in the emulator",
)
def test_the_shipped_kernel_boots_on_virtual_devices(
    router: Router, board: Board
) -> None:
    assert "console=ttyAMA0" in router.run("cat /proc/cmdline").split()
    assert (
        router.returncode("dmesg | grep -q 'printk: console \\[ttyAMA0\\] enabled'")
        == 0
    )
    assert router.run("awk '$2 == \"/rom\" { print $1 }' /proc/mounts") in {
        "/dev/root",
        f"{BOOT_DEVICE}p2",
    }
    # The boot disk, an SD card or an eMMC, on the SD host controller.
    assert router.returncode(f"[ -b {BOOT_DEVICE}p2 ]") == 0
    assert router.run("ls /sys/bus/pci/drivers/sdhci-pci/ | grep -c '^0000:'") == "1"
    nics = router.run("ls /sys/bus/virtio/drivers/virtio_net/ | grep '^virtio'").split()
    assert len(nics) == len(board.ports)
    # OpenWrt builds without WATCHDOG_SYSFS; the driver announces itself
    # instead.
    assert router.returncode("dmesg | grep -q 'i6300ESB timer .*initialized'") == 0
    assert router.returncode("[ -c /dev/watchdog0 ]") == 0


@spec(CAPABILITY, "Drivers for the board's ports", "Port drivers registered")
def test_port_drivers_registered(router: Router, board: Board) -> None:
    # They register at boot, although the emulator has none of their
    # devices.
    drivers = [
        *(f"/sys/bus/platform/drivers/{name}" for name in board.drivers.platform),
        *(f"/sys/bus/pci/drivers/{name}" for name in board.drivers.pci),
    ]
    for driver in drivers:
        assert router.returncode(f"[ -d {driver} ]") == 0, driver


@spec(
    CAPABILITY,
    "BBRv3 as default congestion control",
    "Check congestion control settings",
)
def test_bbr3_is_the_default(router: Router) -> None:
    assert router.run("sysctl -n net.ipv4.tcp_congestion_control") == "bbr3"
    assert router.run("sysctl -n net.core.default_qdisc") == "fq"


@spec(
    CAPABILITY,
    "BBRv3 as default congestion control",
    "Router-originated connections use BBR",
)
def test_local_connection_uses_bbr3(router: Router) -> None:
    # Hold a connection from the router to its own web server open, then
    # look at it once it is established.
    router.run("(sleep 60 | nc 127.0.0.1 80) >/dev/null 2>&1 &")
    info = until(
        lambda: router.try_run("ss -Htin state established 'dport = :80'"),
        timeout=CONNECT_TIMEOUT,
        what="the router's connection to its web server",
    )
    assert re.search(r"\bbbr3\b", info), info


@spec(CAPABILITY, "BBRv3 as default congestion control", "BBRv1 stays available")
def test_bbr_stays_available(router: Router) -> None:
    available = router.run("sysctl -n net.ipv4.tcp_available_congestion_control")
    assert {"bbr", "bbr3"} <= set(available.split()), available


def _changed(*, nested: bool = False) -> set[str]:
    """Return the files that the openwrt series changes.

    With ``nested``, the files that the patches it adds change instead,
    such as the kernel's.
    """
    header = "+diff --git " if nested else "diff --git "
    return {
        line.split()[3].removeprefix("b/")
        for patch in PATCHES.glob("*.patch")
        for line in patch.read_text(encoding="utf-8").splitlines()
        if line.startswith(header)
    }


@spec(CAPABILITY, KERNEL_SOURCE, "Audit kernel patches")
def test_only_bbr3_and_conntrack_s_fix_patch_the_kernel() -> None:
    kernel = {path for path in _changed() if KERNEL_PATCH_DIR.match(path)}
    assert kernel
    assert {path for path in kernel if not OWN_KERNEL_PATCH.match(path)} == set()


@spec(CAPABILITY, KERNEL_SOURCE, "Audit BBRv1's source")
def test_bbr_source_stays_mainline() -> None:
    kernel = _changed(nested=True)
    assert BBR3_SOURCE in kernel
    assert BBR_SOURCE not in kernel


@spec(CAPABILITY, "Standard vermagic", "Install a kmod from the same build")
def test_kmod_of_the_same_build_loads(router: Router, repository: str) -> None:
    router.run(f"apk add --repository {repository}/{KMODS_INDEX} kmod-dummy")
    router.run("modprobe dummy")
    assert "dummy" in router.run("cut -d' ' -f1 /proc/modules").split()


@spec(CAPABILITY, "Standard vermagic", "Reject a kmod with a different kernel config")
def test_kmod_of_another_kernel_is_refused(router: Router) -> None:
    # A kmod depends on kernel=<version>~<vermagic>; a virtual package
    # with the running version but another vermagic has exactly the
    # dependency of a kmod from a build with a different kernel
    # configuration.
    version = router.run("uname -r")
    # The control: the running kernel's own, as its installed package
    # names it (kernel-<version>~<vermagic>-r<release>), installs.
    (installed,) = router.run("apk list --installed kernel | cut -d' ' -f1").split()
    own = f"kernel={installed.removeprefix('kernel-')}"
    assert own.startswith(f"kernel={version}~"), own
    router.run(f"apk add --virtual kmod-orbyt-vermagic-probe '{own}'")
    router.run("apk del kmod-orbyt-vermagic-probe")
    dependency = f"kernel={version}~{'0' * 32}-r1"
    code = router.returncode(
        f"apk add --virtual kmod-orbyt-vermagic-probe '{dependency}'"
    )
    assert code != 0
    assert router.returncode("apk info -e kmod-orbyt-vermagic-probe") != 0


def _lines(path: Path) -> list[str]:
    """Return the lines of a configuration of the build."""
    return path.read_text(encoding="utf-8").splitlines()


@spec(CAPABILITY, "Kernel hardening", "Check the kernel's hardening options")
def test_kernel_hardening_options(build_output: Path) -> None:
    config = _lines(build_output / "kernel.config")
    assert [line for line in HARDENING if line not in config] == []


@spec(CAPABILITY, "Kernel at a random address", "Boot at a random address")
def test_kernel_at_a_random_address(router: Router) -> None:
    # The kernel says so once its offset is a seed's, not only the
    # physical placement's (arch/arm64/kernel/kaslr.c).
    assert router.returncode("dmesg | grep -q 'KASLR enabled$'") == 0


@spec(CAPABILITY, "Kernel at a random address", "Check the bootloader's seed")
def test_the_bootloader_seeds_kaslr(build_output: Path) -> None:
    config = _lines(build_output / "u-boot.config")
    assert [line for line in SEEDING if line not in config] == []
    assert [symbol for symbol in NOT_SEEDING if f"{symbol}=y" in config] == []


@spec(CAPABILITY, "Landlock and Yama", "Check the security modules")
def test_landlock_and_yama_start(router: Router) -> None:
    started = re.search(
        r"LSM: initializing lsm=(\S+)$", router.run("dmesg"), re.MULTILINE
    )
    assert started is not None
    assert tuple(started.group(1).split(",")) == SECURITY_MODULES
    assert router.run("sysctl -n kernel.yama.ptrace_scope") == "1"
