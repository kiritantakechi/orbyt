# Kernel configuration

Both boards run one kernel configuration: upstream's rockchip/armv8 configuration, which already builds in what the RK3399 and the RK3588S need (their GMAC, PCIe host controllers, eMMC and SD controllers, thermal sensors and watchdogs), and the layers below. Each board's build compiles it in the board's own build directory, with the board's CPU tuning: OpenWrt passes `CONFIG_EXTRA_OPTIMIZATION`, which holds the board's `-mcpu`, on to the kernel as well.

Kernel configuration comes from three sources, each responsible for one kind of setting:

| Source | What goes there | Examples |
|---|---|---|
| `CONFIG_KERNEL_*` in `config/kernel.seed` | Symbols for which upstream provides an option in `Config-kernel.in` and that affect package dependencies or host tools | BTF, `BPF_EVENTS`, cgroup |
| `config/kernel.config` | Symbols with no upstream `CONFIG_KERNEL_*` option | F2FS compression, QEMU virt drivers, netkit |
| `patches/openwrt/` | Only BBRv3 modifies kernel source | `hack-6.18/960-bbr3-*` (patch 0061) |

`scripts/config.sh` links `config/kernel.config` to the tree's `env/kernel-config`. It is the last layer of `LINUX_KCONFIG_LIST` (`include/target.mk`), a mechanism upstream supports natively. After the build, `scripts/build.sh` checks it line by line: every line of the kernel config overlay must appear verbatim in the kernel's `.config`.

## Congestion control

The default TCP congestion control is BBRv3, named `bbr3`: Google's `tcp_bbr3` module, from google/bbr's current release, branch `bbr-v3-2026-09-16-01` (674859761ded, on Linux 7.1-rc5), which follows draft-ietf-ccwg-bbr. Openwrt patch 0061 adds the release's thirteen kernel commits as `hack-6.18/960-bbr3-01` to `-13`, a patch each with its author and message; the seven that needed a port to 6.18 note it. It also adds `kmod-tcp-bbr3`, whose `12-tcp-bbr3.conf` sets `net.ipv4.tcp_congestion_control=bbr3`. `files/etc/sysctl.d/13-default-qdisc.conf` sets `fq` for pacing.

BBRv1 stays as mainline has it, under its own name, `bbr`, and `kmod-tcp-bbr` ships beside BBRv3 as a fallback; its `12-tcp-bbr.conf` sorts before `12-tcp-bbr3.conf`, so `bbr3` stays the default. Google keeps BBRv1 beside BBRv3 for a trade-off: BBRv3 coexists better with Reno and CUBIC and keeps queues and losses lower, BBRv1 keeps more throughput at random loss above about 2 %. To switch, set `net.ipv4.tcp_congestion_control=bbr` in `/etc/sysctl.conf`, which is read after `/etc/sysctl.d`, or until the next boot with `sysctl -w`; new connections take it.

The release has no ECN support (its README): BBRv3 reacts to loss and delay only, and the stack negotiates ECN as `net.ipv4.tcp_ecn` says, as for CUBIC. The patches change none of the stack's ECN code.

The kernel's build applies the patches with GNU patch's default fuzz; on 6.18.66 they need none. On a kernel move, check them without fuzz: copy `generic/files/*` into the kernel tarball's tree, then apply `generic/backport-6.18`, `pending-6.18`, `hack-6.18` and `rockchip/patches-6.18`, each in name order, with `patch -p1 -F0`. Refresh a patch that fails in a git tree of that kernel, write the series again with `git -c core.abbrev=9 format-patch --zero-commit --no-signature -N` and rename the files `960-bbr3-NN-…`; then compile `net/` for arm64 with `CONFIG_TCP_CONG_BBR3=m`.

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
