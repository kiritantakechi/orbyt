# Optimization

How the firmware's code is optimized, the packages that opt out of it, and what it costs in size (toolchain-o3, package-tuning).

## Compiler flags

`config/toolchain.seed` sets them, all through OpenWrt's configuration: the spec forbids patching `include/target.mk` (firmware/toolchain). Rust and Go packages derive theirs from the C packages' (packages patches 0040, 0041).

| What | Flags | How |
|---|---|---|
| Target packages | `-Os -pipe -mcpu=generic` and the UB-indicative warnings, then `-fno-caller-saves -fno-plt -O3 -mcpu=<board>` | `TARGET_CFLAGS` is `CONFIG_TARGET_OPTIMIZATION`, then `CONFIG_EXTRA_OPTIMIZATION` (`rules.mk`). Of several `-O` and `-mcpu` flags GCC takes the last, so `-O3` and the board's CPU win. |
| … as a package's build adds to them | LTO and gc-sections, `-fno-semantic-interposition`; the strong stack protector, `-fPIC` and a PIE link, `-D_FORTIFY_SOURCE=3`; RELRO and RELR at the link | `include/package.mk`: `CONFIG_USE_LTO`, `CONFIG_USE_GC_SECTIONS`, `CONFIG_USE_NO_SEMANTIC_INTERPOSITION` (openwrt patch 0060); `include/hardening.mk`: `CONFIG_PKG_CC_STACKPROTECTOR_STRONG`, `CONFIG_PKG_ASLR_PIE_ALL`, `CONFIG_PKG_FORTIFY_SOURCE_3`, `CONFIG_PKG_RELRO_FULL`, `CONFIG_PKG_DT_RELR` (the last two upstream's defaults). |
| Rust packages | opt-level 3, `-Ctarget-cpu=<LITTLE core>` and `-Ctarget-feature=+aes,+sha2`; fat LTO, one codegen unit, unwinding panics, overflow checks; the link's `-z` options | `rust-values.mk`: the opt-level is the last `-O` of `TARGET_CFLAGS` and the CPU the LITTLE core of the last `-mcpu`, with its modifiers (packages patch 0040); the link takes the `-z` options of `TARGET_LDFLAGS` (0039). The rest is upstream's profile. |
| Go packages | `GOARM64=v8.0` (R4S), `v8.2` (R6S) | `golang-values.mk`: the lower level of the last `-mcpu`'s cores (packages patch 0041). |
| The kernel and its modules | `-fno-caller-saves -O3 -mcpu=<board> -O2` | `KCFLAGS` is `CONFIG_EXTRA_OPTIMIZATION` without `-fno-plt`, then `CONFIG_KERNEL_CFLAGS` (`include/kernel.mk`), so its `-O2` comes last. |
| musl | its own level | `toolchain/musl` filters every `-O` flag out. |
| libgcc and libstdc++ | `-O3` | `toolchain/gcc` filters the `-m` flags out; the toolchain every board shares is built without a board's `-mcpu`. |
| BPF objects | clang `-O2` | `include/bpf.mk` |

**Why the kernel stays at `-O2`.** Upstream Linux supports `-O2` and `-Os` only; it dropped the option that built it at `-O3`. Kbuild puts the build's `KCFLAGS` after its own flags, so without `CONFIG_KERNEL_CFLAGS` the shared `-O3` would win. `tests/firmware/test_toolchain.py` checks that it does not.

**No relaxed floating point.** No flag relaxes IEEE semantics: never `-Ofast`, `-ffast-math`, `-funsafe-math-optimizations`, `-ffinite-math-only`, `-fno-signed-zeros`, `-fno-trapping-math` or `-fassociative-math`. ucode's numbers and their JSON encoding, and the rate and overhead arithmetic of qosify and cake, rely on NaN, infinities and signed zeros. `tests/firmware/test_toolchain.py` checks both sets of flags.

**Undefined behavior.** `-O3` relies on code being free of undefined behavior more than `-O2` does. GCC's UB-indicative warnings and a UBSan build find it, and no shared flag masks it (`docs/undefined-behavior.md`).

**Rust for the LITTLE core.** LLVM names no big.LITTLE pair, so a Rust package takes the LITTLE core of the board's `-mcpu`: `cortex-a53` on the R4S, `cortex-a55` on the R6S. GCC schedules the pair for that class too (`aarch64-cores.def`), the in-order core is the one that gains from scheduling, and the big core runs its instructions: rustc gives `cortex-a72` the target features of `cortex-a53`, and `cortex-a76` those of `cortex-a55` and ssbs, which no code generation uses. A package that lowers its C's level (below) lowers its Rust's with it.

**Calls within a shared library.** A shared library calls the functions it exports itself through its symbol table, where another object loaded first could replace them, and the compiler inlines none of those calls. `-fno-semantic-interposition` binds them at build time, as GCC does in a program; a weak definition stays replaceable. It is a package option, not an optimization flag: musl keeps `malloc` and its siblings replaceable on purpose, so the toolchain's libraries are built without it, and the kernel, no shared object, does not need it.

**Packed relative relocations.** Every program and library of the image keeps its relative relocations in a RELR table, which the loader applies from a few kilobytes where a RELA table takes 24 bytes for each (`tests/firmware/test_toolchain.py`). GCC's C++ library alone has a RELA table: the toolchain's own build links it without the packages' flags.

**Hardening.** Every package is built with the strong stack protector, as a position-independent executable and at `_FORTIFY_SOURCE=3` (hardening-baseline D2), where upstream's defaults are the regular stack protector, PIE for some network-facing programs only, and level 1. Level 3 also checks a buffer whose size is known only at run time, such as one from `malloc(n)`; the toolchain's fortify-headers support it since 3.0 (openwrt patch 0066), and at 1.1 every level was level 1; openwrt patch 0068 makes their `sprintf()` trap at a full buffer, which 3.0.3 writes past unchecked. Rust and Go packages follow the C packages: Rust links musl's `ssp_nonshared` for the stack protector, and Go builds with `-buildmode=pie`, podman's own Makefile too (packages patch 0056). catatonit, static because podman runs it inside containers, links as a static PIE (packages patch 0048). A package that cannot be built so opts out in its own Makefile (`PKG_SSP`, `PKG_ASLR_PIE`, `PKG_FORTIFY_SOURCE`), registered below. The kernel's hardening is in `docs/kernel.md`.

**What is left out.** mold's `--icf=safe` folds only functions whose addresses no object takes, which it learns from LLVM's `.llvm_addrsig` sections; GCC writes none, so it would fold nothing, and GCC's own `-fipa-icf` works across the whole program under LTO already. `-fipa-pta` is off at every level in GCC, costly under whole-program LTO, and has a record of wrong code with `-flto`. Rust's `panic=abort` would end the whole proxy where honk catches a panic so that it ends one connection, and Rust's overflow checks stay, as OpenWrt keeps them. honk links jemalloc, its own allocator, already. Profile-guided optimization needs profiles of real workloads on the boards.

The build records the flags in its manifest: the configuration's (`cflags`), the kernel's (`kernel_cflags`), and as packages' builds evaluate them, a C package's (`package_cflags`), a Rust package's opt-level and `RUSTFLAGS` (`rust_opt_level`, `rustflags`) and a Go package's `GOARM64` (`goarm64`); and the version of the toolchain's fortify headers (`fortify_headers`). The tests read them there.

## Opt-outs

A package that fails to build is fixed in its source, by a patch stating its upstream status (`docs/patches.md`). Only a package whose upstream code is right, and that no reasonable patch fixes, opts out, in its own Makefile and by a patch, registered below. The registers and the patch queue correspond one to one.

### LTO

All target packages build with LTO (`CONFIG_USE_LTO=y`). A package that fails under LTO opts out with `PKG_BUILD_FLAGS:=no-lto`.

| Package | Repository | Patch | Failure | Date registered |
|---|---|---|---|---|
| (none) | | | | |

### `-O3`

A package that fails under `-O3` opts out with `TARGET_CFLAGS += -O2`, which comes after the shared flags; a Rust package's opt-level follows it.

| Package | Repository | Patch | Failure | Date registered |
|---|---|---|---|---|
| (none) | | | | |

### Semantic interposition

All target packages build with `-fno-semantic-interposition` (`CONFIG_USE_NO_SEMANTIC_INTERPOSITION=y`). A package whose library must stay replaceable from within opts out with `PKG_BUILD_FLAGS:=semantic-interposition`.

| Package | Repository | Patch | Failure | Date registered |
|---|---|---|---|---|
| (none) | | | | |

### Hardening

All target packages build with the strong stack protector, PIE and `_FORTIFY_SOURCE=3` (`config/toolchain.seed`). A package that fails with one of them opts out with `PKG_SSP:=0`, `PKG_ASLR_PIE:=0` or `PKG_FORTIFY_SOURCE:=0`. Upstream's own opt-outs stay as upstream has them: of the image's packages, glib2 builds without `_FORTIFY_SOURCE`.

| Package | Repository | Patch | Failure | Date registered |
|---|---|---|---|---|
| (none) | | | | |

### Verification log

- 2026-09-28, CI run 36371318405: a full ci profile build (all kmods; 1222 kmod packages, 1382 packages in total) compiled entirely under LTO, and no package needed to opt out.
- 2026-10-05, the dev profile of both boards: every package compiled under `-O3` and LTO, and none needed to opt out. The undefined behavior that GCC's warnings pointed to is fixed by patches (`docs/undefined-behavior.md`).

## Image sizes

The dev profile's images before (`-O2`, 2026-10-04) and after `-O3` (2026-10-05). `-O3` adds about 1.5 MB, 2.5 %, to the root filesystem, which then fills 5.7 % of the 1024 MiB root partition, so no size gate is set.

| Board | | EROFS root | Upgrade image (`sysupgrade.tar.gz`) | Factory image (`factory.img.gz`) |
|---|---|---|---|---|
| NanoPi R4S | `-O2` | 59,351,040 B | 66,057,514 B | 134,783,612 B |
| NanoPi R4S | `-O3` | 60,862,464 B (+2.5 %) | 67,559,235 B (+2.3 %) | 137,787,966 B (+2.2 %) |
| NanoPi R6S | `-O2` | 59,359,232 B | 66,085,377 B | 134,866,601 B |
| NanoPi R6S | `-O3` | 60,882,944 B (+2.6 %) | 67,605,578 B (+2.3 %) | 137,903,410 B (+2.3 %) |

The R4S's dev profile before and after package-tuning (2026-12-12, both on 2a2ab84). The Rust programs, at opt-level 3 where they were at z, are 15.9 MB larger uncompressed; the root filesystem grows by 5.1 MB, 7.9 %, and then fills 6.5 % of the root partition. The shared libraries that now bind their own calls come out smaller, and the Go programs are unchanged on this board, whose level stays v8.0.

| Board | | EROFS root | Upgrade image (`sysupgrade.tar.gz`) | Factory image (`factory.img.gz`) |
|---|---|---|---|---|
| NanoPi R4S | before | 65,036,288 B | 71,678,768 B | 146,021,211 B |
| NanoPi R4S | package-tuning | 70,164,480 B (+7.9 %) | 76,799,202 B (+7.1 %) | 156,247,025 B (+7.0 %) |

| File | Before | Package-tuning |
|---|---|---|
| `usr/bin/honk-core` | 30,219,332 B | 42,892,740 B (+41.9 %) |
| `usr/lib/podman/netavark` | 5,243,912 B | 7,038,984 B (+34.2 %) |
| `usr/lib/podman/netavark-dhcp-proxy-client` | 2,346,456 B | 2,683,432 B (+14.4 %) |
| `usr/bin/einat` | 2,205,920 B | 2,979,304 B (+35.1 %) |
| `usr/lib/podman/aardvark-dns` | 1,306,976 B | 1,658,936 B (+26.9 %) |
| `usr/lib/libucode.so.20261009` | 200,064 B | 187,792 B (−6.1 %) |
| `lib/libubox.so.20261127` | 64,720 B | 63,224 B (−2.3 %) |
| `usr/sbin/tailscaled`, `usr/bin/cloudflared` | 28,154,656 B, 25,815,616 B | the same bytes |
