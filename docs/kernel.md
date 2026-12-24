# Kernel configuration

Both boards run one kernel configuration: upstream's rockchip/armv8 configuration, which already builds in what the RK3399 and the RK3588S need (their GMAC, PCIe host controllers, eMMC and SD controllers, thermal sensors and watchdogs), and the layers below. Each board's build compiles it in the board's own build directory, with the board's CPU tuning: OpenWrt passes `CONFIG_EXTRA_OPTIMIZATION`, which holds the board's `-mcpu`, on to the kernel as well.

Kernel configuration comes from three sources, each responsible for one kind of setting:

| Source | What goes there | Examples |
|---|---|---|
| `CONFIG_KERNEL_*` in `config/kernel.seed` | Symbols for which upstream provides a `CONFIG_KERNEL_*` option (`Config-kernel.in`, `Config-build.in`): OpenWrt writes those after the other layers, so only the seed sets them | BTF, `BPF_EVENTS`, cgroup, the stack protector |
| `config/kernel.config` | Symbols with no upstream `CONFIG_KERNEL_*` option | F2FS compression, QEMU virt drivers, netkit |
| `patches/openwrt/` | Kernel source: BBRv3, and conntrack's counts kept whole when they are read | `hack-6.18/960-bbr3-*` (patch 0061), `pending-6.18/709-netfilter-ctnetlink-*` (patch 0082) |

`scripts/config.sh` links `config/kernel.config` to the tree's `env/kernel-config`. It is the last layer of `LINUX_KCONFIG_LIST` (`include/target.mk`), a mechanism upstream supports natively. After the build, `scripts/build.sh` checks it line by line: every line of the kernel config overlay must appear verbatim in the kernel's `.config`.

## Congestion control

The default TCP congestion control is BBRv3, named `bbr3`: Google's `tcp_bbr3` module, from google/bbr's current release, branch `bbr-v3-2026-09-16-01` (674859761ded, on Linux 7.1-rc5), which follows draft-ietf-ccwg-bbr. Openwrt patch 0061 adds the release's thirteen kernel commits as `hack-6.18/960-bbr3-01` to `-13`, a patch each with its author and message; the seven that needed a port to 6.18 note it. It also adds `kmod-tcp-bbr3`, whose `12-tcp-bbr3.conf` sets `net.ipv4.tcp_congestion_control=bbr3`. `files/etc/sysctl.d/13-default-qdisc.conf` sets `fq` for pacing.

BBRv1 stays as mainline has it, under its own name, `bbr`, and `kmod-tcp-bbr` ships beside BBRv3 as a fallback; its `12-tcp-bbr.conf` sorts before `12-tcp-bbr3.conf`, so `bbr3` stays the default. Google keeps BBRv1 beside BBRv3 for a trade-off: BBRv3 coexists better with Reno and CUBIC and keeps queues and losses lower, BBRv1 keeps more throughput at random loss above about 2 %. To switch, set `net.ipv4.tcp_congestion_control=bbr` in `/etc/sysctl.conf`, which is read after `/etc/sysctl.d`, or until the next boot with `sysctl -w`; new connections take it.

The release has no ECN support (its README): BBRv3 reacts to loss and delay only, and the stack negotiates ECN as `net.ipv4.tcp_ecn` says, as for CUBIC. The patches change none of the stack's ECN code.

The kernel's build applies the patches with GNU patch's default fuzz; on 6.18.68 they need none. On a kernel move, check them without fuzz: copy `generic/files/*` into the kernel tarball's tree, then apply `generic/backport-6.18`, `pending-6.18`, `hack-6.18` and `rockchip/patches-6.18`, each in name order, with `patch -p1 -F0`. Refresh a patch that fails in a git tree of that kernel, write the series again with `git -c core.abbrev=9 format-patch --zero-commit --no-signature -N` and rename the files `960-bbr3-NN-…`; then compile `net/` for arm64 with `CONFIG_TCP_CONG_BBR3=m`.

## Hardening

The kernel takes the hardening options of the Kernel Self Protection Project's recommendations that cost a router little (hardening-baseline D1). `config/kernel.seed` sets the ones OpenWrt has an option for, `config/kernel.config` the rest, in its hardening group.

| Option | What it does |
|---|---|
| `STACKPROTECTOR_STRONG` (seed: `KERNEL_CC_STACKPROTECTOR_STRONG`) | A canary in every function with a local array or whose locals' addresses are taken, not only those with a large buffer |
| `RANDOMIZE_BASE` | The kernel image at a random virtual address (KASLR), from the seed the bootloader passes |
| `RANDOMIZE_MODULE_REGION_FULL` off | Modules at a random place within branch range of the kernel's text, so that their calls into it (nftables, cake, BBRv3) need no veneer |
| `RANDOMIZE_KSTACK_OFFSET_DEFAULT` | Each syscall's kernel stack starts at a random offset |
| `SHADOW_CALL_STACK` | Return addresses also on a shadow stack, which only the function's entry and exit reach, through x18 |
| `INIT_STACK_ALL_ZERO`, `ZERO_CALL_USED_REGS` | Stack variables start zeroed; a function clears the registers it used before it returns |
| `RANDOM_KMALLOC_CACHES` | Sixteen copies of each kmalloc cache, chosen by call site, against heap spraying |
| `BUG_ON_DATA_CORRUPTION` | A corrupted list is an oops instead of a warning |
| `DEBUG_WX` | The boot checks that no kernel mapping is writable and executable |
| `BPF_JIT_ALWAYS_ON` | BPF programs run JIT-compiled only: no interpreter to aim at |
| `SECURITY_DMESG_RESTRICT`, `LDISC_AUTOLOAD` off, `PROC_MEM_NO_FORCE` | The kernel log for root only; no line discipline loaded on a user's ioctl; no write through `/proc/<pid>/mem` past a page's protection |
| `SECURITY` and `SECURITY_NETWORK` (seed), `SECURITY_LANDLOCK`, `SECURITY_YAMA`, `LSM="landlock,yama"` | Landlock, with which a process sandboxes itself, and Yama, which limits ptrace to a process's descendants (`kernel.yama.ptrace_scope` 1) |

**The stack protector is the seed's.** rockchip's configuration chooses the strong stack protector, but OpenWrt writes its own choice after every layer, and its default is regular, so the seed chooses strong.

**KASLR's seed.** An arm64 kernel reads its seed from `/chosen/kaslr-seed` in the device tree, and boots at its link address without one ("KASLR disabled due to lack of seed"). U-Boot writes one as it boots the kernel when it has an RNG driver and no measured boot (`fdt_chosen()`): `uboot/rockchip.config` keeps `DM_RNG` and `RNG_ROCKCHIP`, which both boards' defconfigs enable, for the RK3399's crypto engine and the RK3588S's TRNG, and their device trees enable those (firmware/kernel, "Check the bootloader's seed"). QEMU's `virt` machine writes a seed itself, which the emulator's U-Boot keeps, so the emulator's runs boot at a random address too.

**Shadow call stack, not pointer authentication.** The rockchip configuration builds the kernel with pointer authentication of return addresses (`ARM64_PTR_AUTH_KERNEL`), but neither board's cores implement it: it is ARMv8.3, the RK3399's A72 and A53 are v8.0 and the RK3588S's A76 and A55 v8.2, where its instructions are NOPs. GCC builds the shadow call stack on arm64 since GCC 12.

**An oops restarts the router.** An oops ends the task it happens in with the locks that task holds, and the router would go on half dead, its watchdog still fed. `files/etc/sysctl.d/13-panic-on-oops.conf` sets `kernel.panic_on_oops`, which makes it a panic (failure-paths D19). A panic reboots after `kernel.panic` seconds: 5 from the kernel command line (`uboot/orbyt-ab.env`), then the 3 that base-files' `/etc/sysctl.d/10-default.conf` sets with the other sysctls at boot. `PANIC_ON_OOPS` in the kernel itself stays off, as rockchip has it: a driver's oops as it probes, which the board survives, would keep it from booting at all.

**Left out.** `INIT_ON_ALLOC_DEFAULT_ON` and `INIT_ON_FREE_DEFAULT_ON` zero every page and object, the network drivers' receive pages too, which upstream puts at up to 7 % on some workloads. `KSTACK_ERASE` needs GCC plugins, which OpenWrt's toolchain does not build. `UBSAN_BOUNDS` with traps would stop the kernel on an old-style flexible array of a driver. `MODULE_SIG`: OpenWrt signs the packages a module comes in, not the modules. Branch target identification, E0PD, MTE and EPAN are ARMv8.5 and later, which neither board has. The options' costs are upstream's estimates (`ZERO_CALL_USED_REGS`: under 1 % on most workloads, and an arm64 kernel about 5 % larger); none was measured on the boards.

## Adding symbols to the kernel config overlay

Enabling a symbol often makes a batch of new symbols beneath it visible. Kernel configuration stops outright when it meets a visible symbol with no value, so the new symbols must be given values as well. To find them:

```sh
# inside orbyt-build-fhs, after one complete build of a board (here r4s)
K=$(ls -d "$ORBYT_WORKDIR"/openwrt/build_dir/target-*_r4s/linux-rockchip_armv8/linux-[0-9]*)
TC=$(ls -d "$ORBYT_WORKDIR"/openwrt/staging_dir/toolchain-aarch64_*)
cp "$K/.config" /tmp/try.config
printf '%s\n' CONFIG_NEW_SYMBOL=y >>/tmp/try.config
make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$TC/bin/aarch64-openwrt-linux-musl-" \
  KCONFIG_CONFIG=/tmp/try.config listnewconfig
```

Every symbol listed must be given a value in the kernel config overlay. Also watch the dependencies: for example, `VIRTIO_PCI` sits under `VIRTIO_MENU`, so writing only `VIRTIO_PCI=y` gets silently dropped. The line-by-line check after the build exists to catch exactly this.

## Cost of the virt driver group

So that the shipped kernel can boot unchanged in the QEMU `virt` machine, the kernel config overlay builds in the generic PCIe host controller, the SD host controller on PCI (sdhci-pci, for the factory image as the emulator's boot disk, an SD card or an eMMC; r4s-ab-rollback, board-model), virtio-pci, virtio-net and the i6300esb watchdog. The PL011 serial console is already built in by the rockchip config. Only modern virtio is enabled, not legacy, and all other virtio devices are off, virtio-blk included since the emulator boots from its boot disk on sdhci-pci.

Measured (2026-09-29, kernel 6.18.52): the added object files total 173,008 bytes (text + data + bss), about 169 KiB; the `Image` with BTF is 26,867,720 bytes. Neither board has any of these devices, so these drivers are never probed; they only take up this space.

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
