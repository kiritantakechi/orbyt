# firmware/kernel Specification

## Purpose
Define the firmware kernel version, required kernel subsystems for the eBPF datapath, containers, storage, and hardware/emulator parity, kernel hardening posture, and default TCP congestion control.

## Requirements

### Requirement: Kernel version follows upstream
The firmware kernel version SHALL track the default kernel series selected by OpenWrt's `rockchip` target at the commit pinned in `upstream.lock` (currently `6.18.y`).

#### Scenario: Check running kernel
- **WHEN** the running kernel release is queried on a booted router
- **THEN** it matches the kernel series selected by the `rockchip` target at the pinned `upstream.lock` commit

### Requirement: Provide BTF
The kernel MUST expose built-in BTF type metadata at `/sys/kernel/btf/vmlinux` as well as per-module BTF files for every loaded kernel module.

#### Scenario: Check BTF
- **WHEN** `/sys/kernel/btf/` is inspected after boot
- **THEN** `/sys/kernel/btf/vmlinux` exists and is non-empty, and every loaded kernel module has a matching BTF entry

### Requirement: BPF and cgroup v2
The kernel SHALL enable `bpf()`, the eBPF JIT compiler, BPF tracing/events, `cgroup` BPF program attachment, and `tcx` ingress/egress hooks. Userspace SHALL mount exclusively the unified `cgroup2` hierarchy without enabling legacy cgroup v1 controllers.

#### Scenario: Check cgroup mounts
- **WHEN** mounted cgroup hierarchies are inspected after boot
- **THEN** `/sys/fs/cgroup` is mounted as `cgroup2` and zero legacy cgroup v1 controllers are mounted

#### Scenario: Load a tcx program
- **WHEN** an eBPF program attaches to a network interface's `tcx` ingress hook
- **THEN** attachment succeeds and `bpftool net show` lists the attached program

### Requirement: Root and overlay filesystems built in
The kernel SHALL compile in EROFS (with LZ4 decompression) and F2FS (with compression including `zstd`) directly (`=y`) without relying on loadable kernel modules.

#### Scenario: Boot without loading modules
- **WHEN** the router boots into userspace
- **THEN** the read-only root mounts as `erofs` and `/overlay` mounts as compressed `f2fs` without loading any filesystem kernel module

### Requirement: Same kernel boots in the emulator
The shipped board kernel SHALL build in (`=y`, never as modules) all drivers required by QEMU's `virt` platform so the exact shipped kernel boots unmodified under emulation with full disk, network, and watchdog support:
- `PL011` UART console;
- generic PCIe host controller;
- `sdhci-pci` SD/MMC controller for SD or eMMC boot images;
- `virtio-net` network interfaces;
- `i6300esb` PCI watchdog.

#### Scenario: Shipped kernel boots in the emulator
- **WHEN** QEMU's U-Boot boots the kernel extracted directly from a shipped board factory image
- **THEN** serial console output appears, the boot-disk root filesystem mounts, and all `virtio` NICs plus the `i6300esb` watchdog enumerate cleanly

### Requirement: Drivers for the board's ports
The kernel SHALL automatically register drivers for every physical Ethernet port and backing bus controller on each supported board at boot:
- NanoPi R4S: `dwmac-rk` for the 1 GbE WAN port, plus `r8169` (RTL8111) behind `pcie-rockchip-host` (RK3399 PCIe) for the 1 GbE LAN port;
- NanoPi R6S: `dwmac-rk` for the 1 GbE port, plus `r8169` (RTL8125) behind `pcie-dw-rockchip` (RK3588 DesignWare PCIe) for both 2.5 GbE ports.

#### Scenario: Port drivers registered
- **WHEN** registered platform and PCI drivers are listed on a booted emulator instance (where physical NIC hardware is absent)
- **THEN** the platform bus lists `dwmac-rk` and the board's Rockchip PCIe host driver, and the PCI bus lists `r8169`

### Requirement: Kernel hardening
The kernel SHALL enable low-overhead KSPP hardening options: strong stack protector, AArch64 Shadow Call Stack, per-syscall kernel stack offset randomization, zero-initialized stack variables and call-clobbered registers, randomized `kmalloc` slab caches, `BUG` on corrupted data structures, boot-time `W^X` page-table verification, JIT-only eBPF execution, restricted `dmesg`, disabled tty line-discipline autoload, and blocked forced `/proc/<pid>/mem` writes.

#### Scenario: Check the kernel's hardening options
- **WHEN** the resolved kernel `.config` of a board build is inspected
- **THEN** `STACKPROTECTOR_STRONG`, `SHADOW_CALL_STACK`, `RANDOMIZE_KSTACK_OFFSET_DEFAULT`, `INIT_STACK_ALL_ZERO`, `ZERO_CALL_USED_REGS`, `RANDOM_KMALLOC_CACHES`, `BUG_ON_DATA_CORRUPTION`, `DEBUG_WX`, `BPF_JIT_ALWAYS_ON`, `SECURITY_DMESG_RESTRICT`, and `PROC_MEM_NO_FORCE` are enabled, and `LDISC_AUTOLOAD` is disabled

### Requirement: Kernel at a random address
The kernel SHALL randomize its virtual base address on every boot via KASLR. On physical boards, U-Boot SHALL seed `/chosen/kaslr-seed` in the Flattened Device Tree from the Rockchip hardware RNG; under emulation, QEMU's `virt` machine populates the seed.

#### Scenario: Boot at a random address
- **WHEN** the boot `dmesg` log of a running router is inspected
- **THEN** the kernel reports KASLR active

#### Scenario: Check the bootloader's seed
- **WHEN** a physical board's U-Boot `.config` is inspected
- **THEN** `DM_RNG` and `RNG_ROCKCHIP` are enabled, while measured boot and ARMv8 `SEC_FIRMWARE_ARMV8_PSCI` options that suppress `kaslr-seed` injection remain disabled

### Requirement: Landlock and Yama
The kernel SHALL initialize strictly the `capability`, `landlock` (process self-sandboxing), and `yama` (descendant-only `ptrace`) Linux Security Modules, with no other LSM active.

#### Scenario: Check the security modules
- **WHEN** kernel boot logs and `kernel.yama.ptrace_scope` are inspected on a booted router
- **THEN** LSM initialization lists strictly `capability`, `landlock`, and `yama` in order, and `ptrace_scope` equals `1`

### Requirement: BBRv3 as default congestion control
The default TCP congestion-control algorithm SHALL be Google's BBRv3 (`tcp_bbr3`, registered as `bbr3`) paired with the `fq` default packet scheduler (`qdisc`). Mainline BBRv1 SHALL remain available simultaneously under `bbr` as a runtime fallback without flashing another image.

#### Scenario: Check congestion control settings
- **WHEN** `net.ipv4.tcp_congestion_control` and `net.core.default_qdisc` are queried after boot
- **THEN** their values are `bbr3` and `fq` respectively

#### Scenario: Router-originated connections use BBR
- **WHEN** the router initiates an outbound TCP socket
- **THEN** `ss -ti` reports `bbr3` as that socket's active congestion-control algorithm

#### Scenario: BBRv1 stays available
- **WHEN** `net.ipv4.tcp_available_congestion_control` is queried after boot
- **THEN** both `bbr` and `bbr3` are listed

### Requirement: BBRv3 and conntrack's counts are the only kernel source changes
Project kernel patches modifying Linux source files SHALL be limited strictly to the BBRv3 patch series and the atomic `nf_conntrack` byte/packet counter read fix, and MUST NOT include out-of-tree NAT, fullcone, `shortcut-fe`, or forwarding-offload hacks. BBRv3 SHALL be added alongside mainline `net/ipv4/tcp_bbr.c` without altering BBRv1's implementation.

#### Scenario: Audit kernel patches
- **WHEN** all repository patches touching Linux kernel sources are enumerated
- **THEN** only the BBRv3 patch set and the `conntrack` atomic counter fix appear

#### Scenario: Audit BBRv1's source
- **WHEN** paths modified by the project's kernel patches are listed
- **THEN** `net/ipv4/tcp_bbr3.c` is added while `net/ipv4/tcp_bbr.c` is untouched

### Requirement: Standard vermagic
Kernel module compatibility hashes (`vermagic`) SHALL be computed using upstream OpenWrt's standard kernel-configuration hash and MUST NOT be overridden with synthetic or constant strings.

#### Scenario: Install a kmod from the same build
- **WHEN** any `kmod-*` package produced by the same build run as the booted image is installed
- **THEN** `apk` installs the package cleanly and the module loads into the running kernel

#### Scenario: Reject a kmod with a different kernel config
- **WHEN** installation is attempted for a `kmod-*` package compiled against a different kernel `.config`
- **THEN** `apk` rejects the package due to an unsatisfied kernel `vermagic` dependency
