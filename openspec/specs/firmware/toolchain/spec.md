# firmware/toolchain Specification

## Purpose
Define the target compiler toolchain, linker, binary hardening flags, and per-board `big.LITTLE` CPU optimizations applied across C/C++, Rust, Go, and Linux kernel builds from one shared cross-toolchain.

## Requirements

### Requirement: Target toolchain version
The shared target cross-toolchain SHALL use GCC 15 paired with `musl` libc.

#### Scenario: Check toolchain version
- **WHEN** the compiled target cross-compiler is queried for its version and C library
- **THEN** the GCC major version is `15` and the target C library is `musl`

### Requirement: Optimization flags for big.LITTLE cores
Target C/C++ userspace packages SHALL compile with `-O3` and the board's heterogeneous `-mcpu` tuning (`cortex-a72.cortex-a53+crypto` on NanoPi R4S; `cortex-a76.cortex-a55+crypto` on NanoPi R6S), appended after OpenWrt's baseline `-Os` and generic architecture flags so they take precedence. Only packages declaring an explicit per-package opt-out are exempt.

#### Scenario: Check compile command
- **WHEN** compiler command lines for non-exempt target userspace packages are inspected
- **THEN** `-O3` and the board's `-mcpu` flag appear after baseline `-Os` flags

### Requirement: Rust packages compiled as the C packages
Target Rust crates—and the target Rust standard library linked into them—SHALL match the optimization level of target C packages (`-C opt-level=3`) and target the LITTLE core of the board's big.LITTLE pair (`cortex-a53` on NanoPi R4S; `cortex-a55` on NanoPi R6S), ensuring instruction compatibility across all cores.

#### Scenario: Check a Rust package's flags
- **WHEN** the Cargo release profile and `RUSTFLAGS` passed to a target Rust build are inspected
- **THEN** the optimization level matches the C packages' final `-O` level and `-C target-cpu` names strictly the board's LITTLE core

### Requirement: Go packages for the board's cores
Target Go packages SHALL compile with `GOARM64` set to the highest Armv8 architecture level supported across both core types on the board (`v8.0` on NanoPi R4S; `v8.2` on NanoPi R6S).

#### Scenario: Check a Go package's level
- **WHEN** the `GOARM64` environment value passed to target Go package builds is inspected
- **THEN** it matches the common Armv8 ISA baseline shared by the board's big and LITTLE cores

### Requirement: Kernel at its supported optimization level
The Linux kernel and all `kmod-*` packages SHALL compile at `-O2` (the highest optimization level supported by upstream Linux) alongside the target board's `-mcpu` tuning, independent of userspace `-O3` settings.

#### Scenario: Check the kernel's flags
- **WHEN** board-injected kernel compiler flags are inspected
- **THEN** `-O2` is the effective optimization level and the board's `-mcpu` flag is present

### Requirement: No relaxed floating-point semantics
Neither target userspace packages nor kernel code SHALL compile with flags that violate strict IEEE 754 floating-point semantics: `-Ofast`, `-ffast-math`, `-funsafe-math-optimizations`, `-ffinite-math-only`, `-fno-signed-zeros`, `-fno-trapping-math`, or `-fassociative-math`.

#### Scenario: Check for relaxed floating point
- **WHEN** target package and kernel compiler invocations for a board build are audited
- **THEN** none of the prohibited non-IEEE floating-point flags appears

### Requirement: LTO, mold, and gc-sections by default
Target userspace packages SHALL enable link-time optimization (LTO), link via `mold`, and garbage-collect unused sections (`--gc-sections`) by default. Any package incompatible with one of these options MUST opt out locally in its own package Makefile or patch rather than disabling the optimization globally.

#### Scenario: Package incompatible with LTO
- **WHEN** a specific upstream package cannot link under LTO
- **THEN** LTO is disabled solely in that package's Makefile or patch while remaining active across all other packages

### Requirement: Hardened packages
Target packages SHALL compile with `-fstack-protector-strong`, PIC/PIE (`-fPIC`/PIE executables), and `-D_FORTIFY_SOURCE=3` against level-3 fortify headers (covering runtime-sized buffers), and link with full RELRO (`-z relro -z now`), subject only to explicit per-package Makefile opt-outs. Shipped rootfs images MUST NOT contain fixed-address executables (`ET_EXEC`) or read-only text relocations (`TEXTREL`).

#### Scenario: Check a package's hardening flags
- **WHEN** resolved compiler and linker flags of a non-exempt target package are inspected
- **THEN** the effective flags set `-fstack-protector-strong`, `-fPIC`, `-D_FORTIFY_SOURCE=3`, `-z now`, and `-z relro`

#### Scenario: Check the toolchain's fortify headers
- **WHEN** the `fortify-headers` package version used by a board build is checked
- **THEN** it implements `_FORTIFY_SOURCE` level `3` or newer

#### Scenario: Read the image's programs
- **WHEN** ELF headers of all 64-bit binaries in the rootfs image are inspected
- **THEN** zero AArch64 executables use fixed-address `ET_EXEC` type

#### Scenario: Read the image's dynamic entries
- **WHEN** dynamic sections of all 64-bit ELF objects in the rootfs image are inspected
- **THEN** zero ELF objects carry `DT_TEXTREL` or `DF_TEXTREL` in `DT_FLAGS`

### Requirement: Calls within a shared library bound at build time
Target userspace packages SHALL compile with `-fno-semantic-interposition` (unless a package explicitly opts out) so intra-library calls to exported symbols bind locally and inline at compile time. Core toolchain libraries (`musl`) and the Linux kernel MUST NOT use `-fno-semantic-interposition`, preserving `malloc` family interposability.

#### Scenario: Check a package's flags
- **WHEN** resolved compiler flags of a non-exempt target package are inspected
- **THEN** `-fno-semantic-interposition` is present

#### Scenario: Check the toolchain's and the kernel's flags
- **WHEN** toolchain build flags and board-injected kernel compiler flags are inspected
- **THEN** neither includes `-fno-semantic-interposition`

### Requirement: Packed relative relocations
Every dynamically linked ELF binary and shared library in the rootfs image—across C/C++, Go, and Rust builds—SHALL pack relative relocations into a `DT_RELR` (`.relr.dyn`) table, excepting only `libstdc++.so` linked during initial cross-toolchain bootstrap.

#### Scenario: Read the image's dynamic objects
- **WHEN** ELF dynamic tables across all 64-bit binaries and shared libraries in the rootfs image are inspected
- **THEN** every object carrying relative relocations (other than GCC's `libstdc++`) includes a `RELR` relocation table

### Requirement: Optimization through configuration only
All compiler, linker, and hardening defaults above SHALL be configured via OpenWrt Kconfig seeds and feed build helpers without patching OpenWrt's core flag-definition file `include/target.mk`.

#### Scenario: Audit patch queue
- **WHEN** files touched by `patches/openwrt/` are listed
- **THEN** `include/target.mk` is untouched
