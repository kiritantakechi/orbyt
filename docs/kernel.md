# Kernel configuration

Both supported boards build from a unified `rockchip/armv8` kernel configuration: upstream OpenWrt's target config (which already enables Rockchip GMAC, PCIe host controllers, SD/eMMC controllers, thermal sensors, and DesignWare watchdogs for both RK3399 and RK3588S) layered with the repository inputs below. Each board compiles the kernel in its isolated build directory using its own CPU tuning (`CONFIG_EXTRA_OPTIMIZATION` passes per-board `-mcpu` through to Kbuild).

Kernel configuration is partitioned across three distinct layers:

| Layer | Responsibility | Examples |
|---|---|---|
| `CONFIG_KERNEL_*` in `config/kernel.seed` | Symbols exposed by OpenWrt's build Kconfig (`Config-kernel.in`); OpenWrt evaluates these after target overlays, so they must be set in the seed | BTF, `BPF_EVENTS`, cgroup v2, `KERNEL_CC_STACKPROTECTOR_STRONG` |
| `config/kernel.config` | Raw Linux Kconfig symbols without an OpenWrt `CONFIG_KERNEL_*` wrapper | F2FS compression, QEMU `virt` drivers, `netkit`, KSPP hardening |
| `patches/openwrt/` | Kernel source patches: Google BBRv3 module and atomic `ctnetlink` packet/byte counter snapshots | `hack-6.18/960-bbr3-*` (openwrt patch 0020), `pending-6.18/709-netfilter-ctnetlink-*` (openwrt patch 0019) |

`scripts/config.sh` symlinks `config/kernel.config` to `env/kernel-config` inside the OpenWrt tree, placing it last in `LINUX_KCONFIG_LIST` (`include/target.mk`). After compilation, `scripts/build.sh` verifies line by line that every entry in `config/kernel.config` survived into the built kernel's `.config`.

## Congestion control

The default TCP congestion control algorithm is BBRv3 (`bbr3`), provided by Google's `tcp_bbr3` module from `google/bbr` branch `bbr-v3-2026-09-16-01` (`674859761ded`, following `draft-ietf-ccwg-bbr`). OpenWrt patch 0020 carries the thirteen upstream BBRv3 commits as `hack-6.18/960-bbr3-01` through `-13` (documenting backport adjustments to Linux 6.18) and packages `kmod-tcp-bbr3`, whose `/etc/sysctl.d/12-tcp-bbr3.conf` sets `net.ipv4.tcp_congestion_control=bbr3`. `files/etc/sysctl.d/13-default-qdisc.conf` configures `fq` as `net.core.default_qdisc` for pacing.

Mainline BBRv1 remains unmodified under `bbr` (`kmod-tcp-bbr`), whose `12-tcp-bbr.conf` sorts ahead of `12-tcp-bbr3.conf`. Keeping both modules installed allows immediate runtime switching where high random packet loss (>2%) favors BBRv1 over BBRv3's lower queueing delay and fairer CUBIC/Reno coexistence (`sysctl -w net.ipv4.tcp_congestion_control=bbr`, or persistently in `/etc/sysctl.conf`). Consistent with upstream `google/bbr`, BBRv3 reacts to loss and delay signals only and leaves Linux's standard TCP ECN negotiation untouched.

When rebasing across major kernel bumps, verify zero-fuzz application of the BBRv3 series: overlay `generic/files/*` onto a clean kernel tree, apply `generic/backport-*`, `pending-*`, `hack-*`, and `rockchip/patches-*` in filename order with `patch -p1 -F0`, refresh any conflicting commits in a temporary Git kernel tree (`git -c core.abbrev=9 format-patch --zero-commit --no-signature -N` renamed `960-bbr3-NN-...`), and test-compile `net/` for `arm64` with `CONFIG_TCP_CONG_BBR3=m`.

## Kernel hardening

Orbyt enables low-overhead Kernel Self Protection Project (KSPP) mitigations across `config/kernel.seed` (where OpenWrt exposes a `KERNEL_*` knob) and `config/kernel.config`:

| Kconfig symbol | Mitigation |
|---|---|
| `STACKPROTECTOR_STRONG` (`KERNEL_CC_STACKPROTECTOR_STRONG`) | Inserts stack canaries in all functions containing local arrays or address-taken stack variables |
| `RANDOMIZE_BASE` | Randomizes kernel virtual base address (KASLR) using the device-tree seed |
| `RANDOMIZE_MODULE_REGION_FULL=n` | Places loadable modules randomly within direct branch range of kernel text so hot datapath modules (`nftables`, `cake`, `tcp_bbr3`) avoid indirect call veneers |
| `RANDOMIZE_KSTACK_OFFSET_DEFAULT` | Randomizes kernel stack entry offset on every system call |
| `SHADOW_CALL_STACK` | Maintains return addresses on a dedicated `x18`-indexed shadow call stack |
| `INIT_STACK_ALL_ZERO`, `ZERO_CALL_USED_REGS` | Zero-initializes stack locals and clears caller-saved registers prior to function return |
| `RANDOM_KMALLOC_CACHES` | Partitions `kmalloc` slabs into 16 call-site-hashed caches against heap-spraying exploits |
| `BUG_ON_DATA_CORRUPTION` | Upgrades linked-list corruption checks from warnings to immediate kernel oopses |
| `DEBUG_WX` | Audits kernel page tables at boot to ensure zero mappings are simultaneously writable and executable |
| `BPF_JIT_ALWAYS_ON` | Compiles all BPF programs via native arm64 JIT and removes the in-kernel BPF interpreter |
| `SECURITY_DMESG_RESTRICT`, `LDISC_AUTOLOAD=n`, `PROC_MEM_NO_FORCE` | Restricts `dmesg` to privileged callers, blocks unprivileged TTY line-discipline autoloading, and forbids `/proc/<pid>/mem` writes bypassing page permissions |
| `SECURITY`, `SECURITY_NETWORK`, `SECURITY_LANDLOCK`, `SECURITY_YAMA`, `LSM="landlock,yama"` | Enables Landlock process self-sandboxing and Yama `ptrace` ancestry restrictions (`kernel.yama.ptrace_scope=1`) |

- **Explicit seed override for stack protection:** OpenWrt evaluates `CONFIG_KERNEL_CC_STACKPROTECTOR_*` after target defconfigs, so `config/kernel.seed` explicitly selects `KERNEL_CC_STACKPROTECTOR_STRONG` to prevent OpenWrt's regular default from downgrading Rockchip's setting.
- **KASLR entropy source:** arm64 kernels read `/chosen/kaslr-seed` from the FDT passed by U-Boot (`fdt_chosen()` populates it automatically whenever `DM_RNG` is active and measured boot is disabled). `uboot/rockchip.config` preserves `DM_RNG` and `RNG_ROCKCHIP` for the RK3399 crypto RNG and RK3588S hardware TRNG (`firmware/kernel`, "Check the bootloader's seed"); in emulation, QEMU's `virt` machine injects `/chosen/kaslr-seed` directly.
- **Shadow call stack on ARMv8.0/v8.2:** Rockchip's upstream config enables pointer authentication (`ARM64_PTR_AUTH_KERNEL`, ARMv8.3+), whose `PAC`/`AUT` instructions execute as `NOP`s on Cortex-A72/A53 (ARMv8.0) and Cortex-A76/A55 (ARMv8.2). `SHADOW_CALL_STACK` provides software-enforced return-address protection on both SoCs.
- **Oopses escalate to reboots after boot:** leaving the kernel running after a task oopses risks deadlocks from abandoned locks while the hardware watchdog continues being fed. `files/etc/sysctl.d/13-panic-on-oops.conf` enables `kernel.panic_on_oops=1` once userspace loads sysctls, triggering a clean reboot within `kernel.panic` seconds (`5` on the kernel command line in `uboot/orbyt-ab.env`, tightened to `3` by `/etc/sysctl.d/10-default.conf`), while keeping compile-time `PANIC_ON_OOPS` off so non-fatal early driver probe warnings do not brick boot.
- **Deliberate exclusions:** `INIT_ON_ALLOC_DEFAULT_ON` / `INIT_ON_FREE_DEFAULT_ON` (measurable packet-allocation overhead), `KSTACK_ERASE` (requires GCC plugins absent from OpenWrt's cross toolchain), trapping `UBSAN_BOUNDS` (trips on legacy driver flexible arrays), `MODULE_SIG` (OpenWrt authenticates signed `apk` packages rather than individual `.ko` files), and ARMv8.5+ hardware extensions (`BTI`, `E0PD`, `MTE`, `EPAN`) unsupported by RK3399 and RK3588S.

## Adding symbols to `config/kernel.config`

Enabling a parent Kconfig symbol frequently exposes subordinate options without defaults, causing non-interactive Kbuild configuration to abort. Discover newly exposed symbols against a built board's `.config` inside `orbyt-build-fhs`:

```sh
K=$(ls -d "$ORBYT_WORKDIR"/openwrt/build_dir/target-*_r4s/linux-rockchip_armv8/linux-[0-9]*)
TC=$(ls -d "$ORBYT_WORKDIR"/openwrt/staging_dir/toolchain-aarch64_*)
cp "$K/.config" /tmp/try.config
printf '%s\n' CONFIG_NEW_SYMBOL=y >>/tmp/try.config
make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$TC/bin/aarch64-openwrt-linux-musl-" \
  KCONFIG_CONFIG=/tmp/try.config listnewconfig
```

Assign explicit values in `config/kernel.config` for every symbol reported by `listnewconfig`, and ensure parent menu gates (such as `CONFIG_VIRTIO_MENU=y` above `CONFIG_VIRTIO_PCI=y`) are included so Kbuild does not silently drop dependent options; `scripts/build.sh`'s post-build `.config` check enforces exact preservation.

## QEMU `virt` driver footprint

To boot the exact shipped kernel binary unmodified inside QEMU's `virt` machine, `config/kernel.config` compiles in the generic PCIe host bridge, PCI SDHCI (`sdhci-pci`, attaching the factory image as an emulated SD card or eMMC), modern-only `virtio-pci`, `virtio-net`, and the `i6300esb` PCI watchdog (`PL011` UART is already built into upstream `rockchip/armv8`; `virtio-blk` and legacy virtio remain disabled).

On physical boards, none of these virtual PCI devices exist, so the drivers remain unprobed at a static footprint of ~169 KiB (`173,008` bytes across `.text`, `.data`, and `.bss` out of a ~26.9 MB BTF-enabled `Image`):

| Object file | Bytes |
|---|---|
| `drivers/net/virtio_net.o` | 57,861 |
| `drivers/virtio/virtio_ring.o` | 23,332 |
| `drivers/mmc/host/sdhci-pci-gli.o` | 20,929 |
| `drivers/mmc/host/sdhci-pci-core.o` | 20,007 |
| `drivers/mmc/host/sdhci-pci-o2micro.o` | 9,832 |
| `drivers/net/net_failover.o` | 7,019 |
| `drivers/virtio/virtio_pci_modern.o` | 6,788 |
| `drivers/virtio/virtio.o` | 5,908 |
| `drivers/virtio/virtio_pci_common.o` | 5,572 |
| `drivers/virtio/virtio_pci_modern_dev.o` | 4,944 |
| `net/core/failover.o` | 2,819 |
| `drivers/mmc/host/sdhci-pci-arasan.o` | 2,500 |
| `drivers/watchdog/i6300esb.o` | 2,366 |
| `drivers/pci/controller/pci-host-generic.o` | 1,783 |
| `drivers/mmc/host/sdhci-pci-dwc-mshc.o` | 1,236 |
| `drivers/virtio/virtio_anchor.o` | 112 |
