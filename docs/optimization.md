# Optimization

This document details how Orbyt optimizes and hardens firmware code across C/C++, Rust, Go, and the Linux kernel, how package opt-outs are governed, and the resulting image footprint.

## Compiler and linker flags

All optimization and hardening policies originate from `config/toolchain.seed` without patching OpenWrt's default flag definitions in `include/target.mk` (`firmware/toolchain`). Rust and Go builds derive target optimization and architecture levels directly from the C configuration (openwrt patch 0011, packages patch 0001).

| Component | Effective flags | Mechanism |
|---|---|---|
| Target C/C++ packages | `-Os -pipe -mcpu=generic` + UB-indicative warnings, followed by `-fno-caller-saves -fno-plt -O3 -mcpu=<board>` | `TARGET_CFLAGS` concatenates `CONFIG_TARGET_OPTIMIZATION` and `CONFIG_EXTRA_OPTIMIZATION` (`rules.mk`); GCC honors the final `-O3` and per-board `-mcpu`. |
| Package build & link additions | LTO, `--gc-sections`, `-fno-semantic-interposition`; `-fstack-protector-strong`, `-fPIC`/PIE, `-D_FORTIFY_SOURCE=3`; full RELRO and packed RELR relocations | `include/package.mk`: `CONFIG_USE_LTO`, `CONFIG_USE_GC_SECTIONS`, `CONFIG_USE_NO_SEMANTIC_INTERPOSITION` (openwrt patch 0008); `include/hardening.mk`: `CONFIG_PKG_CC_STACKPROTECTOR_STRONG`, `CONFIG_PKG_ASLR_PIE_ALL`, `CONFIG_PKG_FORTIFY_SOURCE_3`, `CONFIG_PKG_RELRO_FULL`, `CONFIG_PKG_DT_RELR`. |
| Target Rust packages | `opt-level=3`, `-Ctarget-cpu=<LITTLE-core>` with `+aes,+sha2`, fat LTO, `codegen-units=1`, `panic=unwind`, overflow checks, and `TARGET_LDFLAGS` `-z` flags | `include/rust-values.mk` extracts the last `-O` level and LITTLE core + crypto modifiers from `-mcpu` (openwrt patch 0011), forwards `-z` linker flags, and enables `CONFIG_RUST_PANIC_UNWIND` (openwrt patch 0012); per-board `package/libs/libstd-rust` compiles identically. |
| Target Go packages | `GOARM64=v8.0` (NanoPi R4S), `GOARM64=v8.2` (NanoPi R6S) | `golang-values.mk` selects the lower ISA baseline across the board's big.LITTLE core pair (packages patch 0001). |
| Kernel and kmods | `-fno-caller-saves -O3 -mcpu=<board> -O2` | `KCFLAGS` strips `-fno-plt` from `CONFIG_EXTRA_OPTIMIZATION` and appends `CONFIG_KERNEL_CFLAGS=-O2` (`include/kernel.mk`) so `-O2` wins. |
| `musl` libc | Upstream `musl` defaults | `toolchain/musl` strips user `-O` flags. |
| `libgcc` and `libstdc++` | `-O3` (generic arm64) | Shared across boards (`toolchain/gcc` strips `-m*` flags and builds without per-board `-mcpu`). |
| eBPF programs | `clang -O2` | `include/bpf.mk`. |

Key design rationales:

- **Kernel kept at `-O2`.** Upstream Linux supports only `-O2` and `-Os`. Because Kbuild appends `KCFLAGS` after its own `-O2`, setting `CONFIG_KERNEL_CFLAGS="-O2"` prevents `CONFIG_EXTRA_OPTIMIZATION`'s `-O3` from overriding Kbuild (`tests/firmware/test_toolchain.py`).
- **Strict IEEE 754 floating-point semantics.** Relaxed math flags (`-Ofast`, `-ffast-math`, `-funsafe-math-optimizations`, `-ffinite-math-only`, `-fno-signed-zeros`, `-fno-trapping-math`, `-fassociative-math`) are prohibited across packages and kernel: `ucode` numeric/JSON handling and `qosify`/`cake` bandwidth calculations depend on IEEE NaN, infinity, and signed-zero behavior (`tests/firmware/test_toolchain.py`).
- **Zero masked undefined behavior.** Aggressive `-O3` optimization requires strict standards compliance; undefined behavior is uncovered and patched via GCC UB-indicative warnings and trapping UBSan runs ([undefined-behavior.md](undefined-behavior.md)).
- **Rust tuned for the LITTLE core.** Because LLVM lacks combined big.LITTLE `-Ctarget-cpu` descriptors, Rust compiles for the board's in-order LITTLE core (`cortex-a53` on R4S, `cortex-a55` on R6S) with crypto extensions—matching GCC's own big.LITTLE instruction scheduler (`aarch64-cores.def`) while remaining 100% compatible with the out-of-order big cores.
- **Intra-library binding (`-fno-semantic-interposition`).** Allows shared libraries to inline and direct-call their own exported non-weak symbols rather than routing internal calls through the PLT. Applied strictly to target packages so `musl` retains symbol interposability for `malloc` and family.
- **Packed RELR relative relocations.** All dynamically linked binaries and shared libraries pack relative relocations into compact `DT_RELR` tables rather than 24-byte `RELA` entries (`tests/firmware/test_toolchain.py`), with only the shared toolchain's `libstdc++` exempt.
- **Userspace hardening.** Every package builds with `-fstack-protector-strong`, full PIE, full RELRO (`-z relro -z now`), and `-D_FORTIFY_SOURCE=3` (incorporating runtime dynamic object-size checks via `fortify-headers` 3.0.3 in openwrt patch 0017, plus bounded `sprintf()` trapping in openwrt patch 0018). Rust links `musl`'s `ssp_nonshared`, Go passes `-buildmode=pie` (including `podman` via packages patch 0034), and `catatonit` links as `static-pie` (packages patch 0030). Kernel hardening is covered in [kernel.md](kernel.md).
- **Deliberate exclusions.** `mold --icf=safe` (no-op without LLVM `.llvm_addrsig` sections; GCC LTO `-fipa-icf` already folds across translation units), `-fipa-pta` (compile-time and LTO codegen risk), `panic=abort` on Rust (`honk` catches panics at connection boundaries), dynamic `libstd-rust` (`CONFIG_RUST_PREFER_DYNAMIC` blocks cross-crate fat LTO), and PGO (requires hardware trace collection).

`scripts/build.sh` records evaluated compiler flags (`cflags`, `kernel_cflags`, `package_cflags`, `rust_opt_level`, `rustflags`, `goarm64`, and `fortify_headers`) in `manifest.json` for automated verification by `tests/firmware/test_toolchain.py`.

## Opt-outs

Packages that fail to compile under these defaults are fixed at the source via upstream-bound patches ([patches.md](patches.md)). Only packages whose upstream semantics legitimately forbid an optimization or hardening flag may opt out in their own `Makefile`, and every opt-out must correspond one-to-one with an entry below.

### LTO

All target packages build with LTO (`CONFIG_USE_LTO=y`). Incompatible packages opt out via `PKG_BUILD_FLAGS:=no-lto`.

| Package | Repository | Patch | Failure |
|---|---|---|---|
| (none) | | | |

### `-O3`

Packages incompatible with `-O3` append `TARGET_CFLAGS += -O2` after shared flags.

| Package | Repository | Patch | Failure |
|---|---|---|---|
| (none) | | | |

### Semantic interposition

All target packages build with `-fno-semantic-interposition` (`CONFIG_USE_NO_SEMANTIC_INTERPOSITION=y`). Packages requiring internal symbol interposition opt out via `PKG_BUILD_FLAGS:=semantic-interposition`.

| Package | Repository | Patch | Failure |
|---|---|---|---|
| (none) | | | |

### Hardening

All target packages build with `-fstack-protector-strong`, PIE, and `_FORTIFY_SOURCE=3` (`config/toolchain.seed`). Packages requiring an exception opt out via `PKG_SSP:=0`, `PKG_ASLR_PIE:=0`, or `PKG_FORTIFY_SOURCE:=0` (upstream's own pre-existing opt-outs, such as `glib2` disabling `_FORTIFY_SOURCE`, remain unchanged).

| Package | Repository | Patch | Failure |
|---|---|---|---|
| (none) | | | |

## Image footprint

On the `dev` profile, the compressed EROFS root filesystem occupies ~70 MB (~6.5% of the 1024 MiB root partition), leaving ample headroom without needing artificial size gates:

| Artifact | Representative size |
|---|---|
| EROFS root filesystem | ~70.2 MB |
| Single-slot upgrade archive (`sysupgrade.tar.gz`) | ~76.8 MB |
| Dual-slot factory image (`factory.img.gz`) | ~156.2 MB |

Compiling C/C++ packages at `-O3` instead of `-O2` increases rootfs size by ~2.5%, while compiling Rust packages at `opt-level=3` instead of upstream's `opt-level=z` adds ~7.9% (primarily in `honk-core`, which grows from ~30 MB to ~43 MB).
