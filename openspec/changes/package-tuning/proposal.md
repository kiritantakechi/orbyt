# Proposal

## Why

On 2026-12-12 the maintainer asked whether the build has `-march=native`, `-flto` and `-fno-semantic-interposition` ("我们现在有`-march=native`和`-flto` + `-fno-semantic-interposition`吗"), and agreed to an audit of the build's flags for the router's speed, followed by one change with what holds up ("可以，开个串吧").

The audit found the C side tuned and the rest not:

- **C**: every target package compiles at `-O3` with the board's `-mcpu` (the cross-compiling counterpart of `-march=native`), under LTO, with mold and gc-sections (toolchain-o3). OpenWrt already packs relative relocations (`CONFIG_PKG_DT_RELR`, on by default for aarch64): libc, procd, dnsmasq and tailscaled carry RELR tables. No package has `-fno-semantic-interposition`, so a shared library calls the functions it exports itself through its symbol table, and LTO inlines none of them.
- **Rust**: the packages feed's `rust-values.mk` compiles every target crate at `opt-level=z`, overriding the crate's own profile (honk's asks for `s`), for the architecture's baseline CPU, and links without `TARGET_LDFLAGS`. honk, the proxy that carries every proxied connection, is thus built for size and for any core, and its 29 MB binary keeps 1.4 MB of RELA relocations. einat, netavark and aardvark-dns are built the same way. Fat LTO, one codegen unit and jemalloc (honk's) are in place already.
- **Go**: `GOARM64` comes from `CONFIG_CPU_TYPE`, which is `generic` for rockchip/armv8, so both boards get `v8.0`, also the R6S, whose cores implement v8.2.

## What Changes

- **Rust packages compiled as the C packages** (packages patch 0040): the release profile's opt-level is the last `-O` of `TARGET_CFLAGS` (`3`), and `-Ctarget-cpu` the LITTLE core of the last `-mcpu` (`cortex-a53`, `cortex-a55`), with its feature modifiers.
- **Rust links take the packages' `-z` options** (packages patch 0039, a backport of OpenWrt's own Rust helpers): packed relative relocations, as C's.
- **Go for the board's cores** (packages patch 0041): `GOARM64` from the cores of the last `-mcpu`, the lower of a big.LITTLE pair: `v8.0` for the R4S, `v8.2` for the R6S.
- **Calls within a shared library bound at build time** (openwrt patch 0060, `CONFIG_USE_NO_SEMANTIC_INTERPOSITION`): target packages compile with `-fno-semantic-interposition`; the toolchain's libraries and the kernel do not. A package opts out with `PKG_BUILD_FLAGS:=semantic-interposition`.
- **The manifest records the flags as packages see them**: a C package's, a Rust package's opt-level and `RUSTFLAGS`, a Go package's `GOARM64`.
- **Left out, with reasons in the design**: mold's `--icf=safe`, `-fipa-pta`, Rust's `panic=abort`, dropping Rust's overflow checks, mimalloc, Go's PGO.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/toolchain`: Rust packages compiled as the C packages; Go packages for the board's cores; calls within a shared library bound at build time; packed relative relocations in every program and library of the image (new requirements).

## Impact

- `patches/packages/0039`–`0041`, `patches/openwrt/0060`; `config/toolchain.seed` sets `CONFIG_USE_NO_SEMANTIC_INTERPOSITION`.
- The host stage's cache key moves (`lang/rust`, `lang/golang` and the board-neutral configuration change): CI builds the host stage anew once; the cross toolchain's flags stay the same.
- Every target package is compiled anew; the Rust programs grow (opt-level 3) and lose their RELA tables (RELR).
- `scripts/build.sh` and the tests' `Manifest`: four optional fields; a manifest without them (a drill base's) still reads.
- Tests: `tests/firmware/test_toolchain.py` (five scenarios), `tests/unit/test_elf.py`; `orbyt_tests.model.elf`, which `orbyt_tests.sandbox.oci` now takes `needed` from.
- `docs/optimization.md`, `docs/patches.md`.
