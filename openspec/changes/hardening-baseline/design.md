# Design

## Context

- OpenWrt composes the kernel configuration from the generic `config-6.18`, the target's (`rockchip/armv8/config-6.18`) and `env/kernel-config` (`config/kernel.config`), then appends every `CONFIG_KERNEL_*` option of `.config` under its kernel name (`include/kernel-defaults.mk`). Those options (`config/Config-kernel.in`, `config/Config-build.in`) win over every layer: rockchip's `STACKPROTECTOR_STRONG=y` loses to OpenWrt's default, `KERNEL_CC_STACKPROTECTOR_REGULAR`.
- The generic configuration leaves the Kernel Self Protection Project's options off: no `RANDOMIZE_BASE`, `SHADOW_CALL_STACK`, `INIT_STACK_ALL_ZERO`, `RANDOMIZE_KSTACK_OFFSET`, `RANDOM_KMALLOC_CACHES`, and no `SECURITY` at all. OpenWrt offers `KERNEL_SECURITY` and `KERNEL_SECURITY_NETWORK`, but Landlock and Yama only through the configuration.
- An arm64 kernel takes its KASLR seed from `/chosen/kaslr-seed`. U-Boot 2026.10 writes one in `fdt_chosen()` when it has `DM_RNG` and neither `MEASURED_BOOT` nor `ARMV8_SEC_FIRMWARE_SUPPORT`; both boards' defconfigs have `DM_RNG` and `RNG_ROCKCHIP`, and their device trees enable the RK3399's crypto engines and the RK3588S's TRNG. Both boards start the kernel with `bootm`. QEMU's `virt` machine writes its own seed (`dtb-randomness`, on by default), which the emulator's U-Boot does not overwrite.
- `include/hardening.mk` gives each package the flags of `CONFIG_PKG_CC_STACKPROTECTOR_*`, `CONFIG_PKG_ASLR_PIE_*`, `CONFIG_PKG_FORTIFY_SOURCE_*` and `CONFIG_PKG_RELRO_*`, unless its Makefile opts out (`PKG_SSP`, `PKG_ASLR_PIE`, `PKG_FORTIFY_SOURCE`, `PKG_RELRO`). Upstream's defaults: the regular stack protector, PIE for packages that ask (`PKG_ASLR_PIE_REGULAR`), `_FORTIFY_SOURCE=1`, full RELRO.
- The toolchain's fortify-headers are 1.1 (2019): every level is level 1. Level 3 needs `__builtin_dynamic_object_size` (GCC 12 and later; the toolchain is GCC 15.3) and fortify-headers 3. OpenWrt moved to 2.3.3 on 2025-10-05 and reverted on 2025-10-28 for three packages' build failures; 3.0.3 (2026-11-10) is the current release.

## Decisions

### D1. The kernel takes KSPP's options that cost a router little

`config/kernel.seed` sets the options OpenWrt has a symbol for, since only it can: `KERNEL_CC_STACKPROTECTOR_STRONG`, `KERNEL_SECURITY`, `KERNEL_SECURITY_NETWORK`. `config/kernel.config` sets the rest, in a group of its own: `RANDOMIZE_BASE`; `RANDOMIZE_KSTACK_OFFSET_DEFAULT`; `SHADOW_CALL_STACK`; `INIT_STACK_ALL_ZERO`, `ZERO_CALL_USED_REGS`; `RANDOM_KMALLOC_CACHES`; `BUG_ON_DATA_CORRUPTION`, `DEBUG_WX`; `BPF_JIT_ALWAYS_ON`; `SECURITY_DMESG_RESTRICT`, `LDISC_AUTOLOAD` off, `PROC_MEM_NO_FORCE`; `SECURITY_LANDLOCK`, `SECURITY_PATH` (which Landlock selects), `SECURITY_YAMA`, `LSM="landlock,yama"`. `RANDOMIZE_MODULE_REGION_FULL` is off: modules then lie at a random place within branch range of the kernel's text, and their calls into it (nftables, cake, BBRv3) need no veneer. `uboot/rockchip.config` keeps `DM_RNG` and `RNG_ROCKCHIP`, the seed's source.

Return addresses get a shadow call stack rather than pointer authentication: rockchip's configuration has `ARM64_PTR_AUTH_KERNEL`, but its instructions are NOPs on the boards' cores (ARMv8.0 and v8.2; it is v8.3). GCC builds the shadow call stack on arm64 since 12.

Left out: `INIT_ON_ALLOC_DEFAULT_ON` and `INIT_ON_FREE_DEFAULT_ON` (they zero the network drivers' receive pages too; upstream gives up to 7 %), `KSTACK_ERASE` (GCC plugins, which OpenWrt's toolchain lacks), `UBSAN_BOUNDS` traps (they would stop the kernel on a driver's old-style flexible array), `PANIC_ON_OOPS` (rockchip's choice, off, stays), `MODULE_SIG` (OpenWrt signs packages, not modules), `BPF_LSM` (nothing loads LSM programs), BTI, E0PD, MTE and EPAN (ARMv8.5 and later).

Alternatives: setting the stack protector in the overlay does nothing, as OpenWrt writes its choice after it; OpenWrt's `CONFIG_LSM` names modules the kernel lacks (lockdown, LoadPin, SafeSetID, integrity), and not Landlock.

### D2. Packages hardened through OpenWrt's options

`config/toolchain.seed` sets `CONFIG_PKG_CC_STACKPROTECTOR_STRONG`, `CONFIG_PKG_ASLR_PIE_ALL` and `CONFIG_PKG_FORTIFY_SOURCE_3`; full RELRO and RELR are upstream's defaults already. A C package then compiles with `-fstack-protector-strong`, `-fPIC` and `-D_FORTIFY_SOURCE=3` and links as PIE (`hardened-ld-pie.specs`); busybox is built as PIE (`BUSYBOX_DEFAULT_PIE`); a Rust package links musl's `ssp_nonshared`, and rustc links PIE on musl targets by default; a Go package builds with `-buildmode pie`, linked externally as before, and podman, which builds through its own Makefile, passes it too (packages patch 0056): built as an ordinary program, its code went into a PIE with text relocations, which musl's loader cannot apply; catatonit, static because podman runs it inside containers, links as a static PIE (packages patch 0048). A package that cannot be built so opts out in its own Makefile, by a patch registered in `docs/optimization.md`; upstream's own opt-outs stay (glib2's `PKG_FORTIFY_SOURCE:=0`).

The tests read what the build did: the manifest's `package_cflags` (the flags as a package's build evaluates them) and every ELF file of the image, none of which may be a fixed-address program (`ET_EXEC`).

Alternatives: GCC's own defaults (`GCC_DEFAULT_PIE`, `GCC_DEFAULT_SSP`) would also build the toolchain's libraries so and ignore the packages' opt-outs; `_FORTIFY_SOURCE=2`, the survey's proposal, checks no more than level 1 with fortify-headers; level 3 adds the sizes known only at run time, at the cost of computing them where the compiler can.

### D3. fortify-headers 3.0.3, for level 3

Openwrt patch 0066 updates `toolchain/fortify-headers` to 3.0.3, drops two of its three patches, which upstream took in other forms, and refreshes the third: GCC still warns `-Wformat-nonliteral` of the format `snprintf()` and `sprintf()` pass on, which ustream-ssl, libubox and ucode make an error. The revert's causes are gone in 3.0.3: no `FORTIFY_USE_NATIVE_CHK` tested by value, no C++ comment, and its one cast keeps `const`. The manifest records the headers' version (`fortify_headers`), which a test requires to be 3 or later: dropping the patch on a bump while upstream stays at 1.1 fails it.

3.0.3's `sprintf()` and `vsprintf()` bound the write by the least room the buffer can have (`__builtin_object_size` type 2) and call the unchecked function when it is 0, which type 2 also is for a known buffer with no room left: a write at a buffer's end goes unchecked, and GCC warns `-Warray-bounds` of that call where it knows the room is gone (mbedtls' `programs/ssl` failed at `-Werror`). Openwrt patch 0068 carries a fortify-headers patch that traps when the most room, type 0, is 0 too, meant for upstream.

Level 3 also knows the room left behind a pointer into a buffer, and traps a call whose size names more than that, even where the data written fits: rpcd-mod-rrdns passed `snprintf()` 63 for the 9 bytes its reverse name had left, and rpcd died on every IPv6 lookup. Luci patch 0009 passes the room left; the system suites are what finds such a call, as GCC warns of none.

Alternative: GCC's own `_FORTIFY_SOURCE` needs the C library's `__*_chk` functions, which musl does not have.

### D4. The pins found behind upstream

The flake's BPF compiler moves from LLVM 21 to 23 (23.1.6) and doona's Node.js from 24 to 26 (26.14.0, the LTS), both nixpkgs 26.11's. Packages patch 0045 moves crun to 1.31 and 0046 podman to 6.2.1, both past the seven-day cooldown and both with security fixes. OpenSSL 3.5.10 comes with the weekly bump; tailscale 1.106.5 and miniupnpd 2.3.12 wait for their cooldown (2026-12-18 and 2026-12-17); TF-A 2.16 waits for OpenWrt.

## Risks / Trade-offs

- [A package fails to build at level 3 or as PIE] → it opts out in its own Makefile, registered, as with LTO; the build finds out on its first run.
- [A program with an overflow now stops] → that is the purpose: a fortified call that would overflow traps instead of corrupting memory.
- [Costs] → upstream's estimates: `ZERO_CALL_USED_REGS` under 1 % and an arm64 kernel about 5 % larger; a page of shadow stack per task; position-independent code on arm64 addresses data PC-relative, as before, and `-fno-semantic-interposition` keeps a library's calls of its own functions direct. None was measured on the boards.
- [Yama's scope 1] → a debugger attaches only to its own children unless it runs as root, which keeps `CAP_SYS_PTRACE`; no service of the image traces another.
- [`BUG_ON_DATA_CORRUPTION` in an interrupt panics] → the kernel reboots after `panic=5` and the watchdog would reset it anyway: a corrupted list is not one to run on.
