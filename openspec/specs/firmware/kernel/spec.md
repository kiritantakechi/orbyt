# firmware/kernel Specification

## Purpose
Define the firmware kernel's version, the kernel features that the eBPF datapath, containers, and storage require, and the default TCP congestion control algorithm.

## Requirements

### Requirement: Kernel version follows upstream
The kernel version SHALL equal the version that the rockchip target selects by default in the pinned upstream commit, currently the 6.18.y series.

#### Scenario: Check running kernel
- **WHEN** the running kernel version is inspected on the router
- **THEN** the version matches the kernel version that the rockchip target selects in the upstream commit pinned for this build

### Requirement: Provide BTF
The kernel MUST provide its own BTF type information (`/sys/kernel/btf/vmlinux`), and BTF for each loaded kernel module.

#### Scenario: Check BTF
- **WHEN** `/sys/kernel/btf/` is inspected after boot
- **THEN** `vmlinux` exists and is not empty, and loaded modules have their corresponding BTF files

### Requirement: BPF and cgroup v2
The kernel SHALL enable the BPF syscall, the BPF JIT, BPF events, cgroups with BPF attach support, and tcx. The system SHALL mount only the unified cgroup v2 hierarchy, and MUST NOT enable the v1 memory controller.

#### Scenario: Check cgroup mounts
- **WHEN** the cgroup mounts are inspected after boot
- **THEN** `/sys/fs/cgroup` is cgroup2, and no v1 controller is mounted

#### Scenario: Load a tcx program
- **WHEN** a BPF program is attached at the tcx ingress of a network port
- **THEN** the attach succeeds and `bpftool net show` lists it

### Requirement: Root and overlay filesystems built in
The kernel SHALL build in EROFS (including lz4 decompression) and F2FS with compression (including zstd), without depending on any loadable module.

#### Scenario: Boot without loading modules
- **WHEN** the router boots
- **THEN** the root filesystem mounts as erofs and the overlay mounts as f2fs with compression, and no filesystem module is loaded along the way

### Requirement: Same kernel boots in the emulator
The kernel SHALL build in the drivers the QEMU `virt` platform needs:
- PL011 serial;
- the generic PCIe host controller;
- an SD host controller on PCI (sdhci-pci) for the boot disk, whether an SD card or an eMMC;
- virtio network devices;
- the i6300esb watchdog.

The shipped kernel then boots in the emulator without modification and uses the boot disk, the network and the watchdog. These drivers MUST be built into the kernel, not as modules.

#### Scenario: Shipped kernel boots in the emulator
- **WHEN** the emulator's U-Boot boots the kernel of the shipped factory image
- **THEN** the serial console produces output, the root filesystem on the boot disk is mounted, and every virtio NIC and the watchdog device are detected

### Requirement: Drivers for the board's ports
The kernel SHALL register the drivers of all of the board's network ports at boot, with no manual step:
- on the NanoPi R4S: the Rockchip GMAC driver (dwmac-rk) for its 1 GbE WAN port, and the RTL8111 driver (r8169) for its LAN port behind the RK3399 PCIe host controller (pcie-rockchip-host);
- on the NanoPi R6S: the Rockchip GMAC driver for its 1 GbE port, and the RTL8125 driver (r8169) for its two 2.5 GbE ports behind the RK3588 DesignWare PCIe host controllers (pcie-dw-rockchip).

#### Scenario: Port drivers registered
- **WHEN** the drivers registered with the kernel are listed after boot in the emulator, which has none of these devices, so that the drivers wait for theirs
- **THEN** the platform bus lists the Rockchip GMAC driver and the board's PCIe host controller driver, and the PCI bus lists the r8169 driver

### Requirement: Kernel hardening
The kernel SHALL be built with the Kernel Self Protection Project's recommendations that cost little: the strong stack protector and a shadow call stack; a random stack offset per system call; zeroed stack variables and cleared call-used registers; random kmalloc caches; a stop on a corrupted list and a boot check for writable and executable mappings; BPF through the JIT only; the kernel log for privileged processes only, no line discipline autoload, no forced write through `/proc/<pid>/mem`.

#### Scenario: Check the kernel's hardening options
- **WHEN** the kernel configuration of a board's build is read
- **THEN** it sets `STACKPROTECTOR_STRONG`, `SHADOW_CALL_STACK`, `RANDOMIZE_KSTACK_OFFSET_DEFAULT`, `INIT_STACK_ALL_ZERO`, `ZERO_CALL_USED_REGS`, `RANDOM_KMALLOC_CACHES`, `BUG_ON_DATA_CORRUPTION`, `DEBUG_WX`, `BPF_JIT_ALWAYS_ON`, `SECURITY_DMESG_RESTRICT` and `PROC_MEM_NO_FORCE`, and leaves `LDISC_AUTOLOAD` unset

### Requirement: Kernel at a random address
The kernel SHALL place its image at a random virtual address at every boot (KASLR). The boards' U-Boot SHALL seed it from the SoC's random number generator, through `/chosen/kaslr-seed` in the device tree it starts the kernel with; in the emulator, QEMU's `virt` machine seeds it.

#### Scenario: Boot at a random address
- **WHEN** the kernel log of the router's boot is read
- **THEN** the kernel reports KASLR enabled

#### Scenario: Check the bootloader's seed
- **WHEN** the U-Boot configuration of a board's build is read
- **THEN** it has the driver model's RNG uclass and the Rockchip RNG driver, and neither measured boot nor the ARMv8 secure firmware support, under which U-Boot leaves the seed out

### Requirement: Landlock and Yama
The kernel SHALL start the Landlock security module, with which a process sandboxes itself, and Yama, which lets a process trace only its descendants, and no security module but those and the capability module.

#### Scenario: Check the security modules
- **WHEN** the kernel log of the router's boot and Yama's ptrace scope are read
- **THEN** the kernel initialized the capability module, Landlock and Yama, in that order and no other, and the ptrace scope is 1

### Requirement: BBRv3 as default congestion control
The system's default TCP congestion control SHALL be BBRv3, Google's `tcp_bbr3` module under its name `bbr3`, and the default queueing discipline SHALL be fq. Mainline BBRv1 SHALL stay available under its own name, `bbr`, as a fallback that needs no other image.

#### Scenario: Check congestion control settings
- **WHEN** `net.ipv4.tcp_congestion_control` and `net.core.default_qdisc` are read after boot
- **THEN** they are `bbr3` and `fq` respectively

#### Scenario: Router-originated connections use BBR
- **WHEN** the router itself opens a TCP connection
- **THEN** `ss -ti` shows bbr3 as the congestion control for that connection

#### Scenario: BBRv1 stays available
- **WHEN** `net.ipv4.tcp_available_congestion_control` is read after boot
- **THEN** it lists `bbr` beside `bbr3`

### Requirement: BBRv3 and conntrack's counts are the only kernel source changes
The only patches that modify kernel source SHALL be the BBRv3 set and the fix that keeps conntrack's counts whole when they are read, and they MUST NOT include NAT, fullcone, shortcut-fe, or other forwarding acceleration patches. The BBRv3 set SHALL add BBRv3 beside BBRv1 and leave BBRv1's source as mainline has it.

#### Scenario: Audit kernel patches
- **WHEN** all patches in the patch queue that modify kernel source are listed
- **THEN** only the BBRv3 series and the fix of conntrack's counts are among them

#### Scenario: Audit BBRv1's source
- **WHEN** the files that the kernel patches change are listed
- **THEN** `net/ipv4/tcp_bbr3.c` is among them, and `net/ipv4/tcp_bbr.c` is not

### Requirement: Standard vermagic
The kernel module version identifier (vermagic) SHALL be computed the standard upstream OpenWrt way, and MUST NOT be replaced with a fixed value unrelated to the kernel configuration.

#### Scenario: Install a kmod from the same build
- **WHEN** any kmod from the same build as the image is installed on the router
- **THEN** the installation succeeds and the module loads normally

#### Scenario: Reject a kmod with a different kernel config
- **WHEN** installing a kmod produced by a build with a different kernel configuration is attempted
- **THEN** the package manager refuses to install it because the kernel dependency is not satisfied
