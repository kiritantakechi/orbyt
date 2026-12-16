# firmware/toolchain Specification

## Purpose
Define the compiler version, linker, and optimization flags for target packages, so that each board's system is optimized for its big.LITTLE CPU cores, built with one toolchain that every board shares.

## Requirements

### Requirement: Target toolchain version
The target toolchain SHALL use GCC 15 and musl libc.

#### Scenario: Check toolchain version
- **WHEN** the version of the built target cross compiler is inspected
- **THEN** the GCC major version is 15 and the C library is musl

### Requirement: Optimization flags for big.LITTLE cores
Target userspace packages SHALL be compiled with `-O3` and the `-mcpu` of the board they are built for: `cortex-a72.cortex-a53+crypto` for the NanoPi R4S, `cortex-a76.cortex-a55+crypto` for the NanoPi R6S. These two flags MUST come after the default `-Os` and generic CPU flags, so that they take effect. Only packages that explicitly declare an opt-out are exempt.

#### Scenario: Check compile command
- **WHEN** the actual compile command of any target userspace package that has not declared an opt-out is inspected
- **THEN** the command contains `-O3` and the `-mcpu` of the board it is built for, positioned after `-Os`

### Requirement: Rust packages compiled as the C packages
Target Rust packages SHALL be compiled at the optimization level of the target C packages, and for the board's CPU: the LITTLE core of its `-mcpu`, `cortex-a53` for the NanoPi R4S and `cortex-a55` for the NanoPi R6S, whose instructions the big core runs as well. A package that lowers its C's level lowers its Rust's with it.

#### Scenario: Check a Rust package's flags
- **WHEN** the release profile and the compiler flags a target Rust package's build hands to cargo are inspected
- **THEN** its optimization level is that of the C packages' last `-O`, and the flags name the LITTLE core of the board's `-mcpu` as the target CPU, and no other

### Requirement: Go packages for the board's cores
Target Go packages SHALL be compiled for the Arm architecture level that both cores of the board implement (`GOARM64`): `v8.0` for the NanoPi R4S, `v8.2` for the NanoPi R6S.

#### Scenario: Check a Go package's level
- **WHEN** the `GOARM64` a target Go package's build hands to the Go compiler is inspected
- **THEN** it is the lower level of the two cores of the board's `-mcpu`

### Requirement: Kernel at its supported optimization level
The kernel and its modules SHALL be compiled with `-O2`, the optimization level upstream Linux supports, whatever level the target packages use, and with the `-mcpu` of the board they are built for.

#### Scenario: Check the kernel's flags
- **WHEN** the flags a board's build adds to the kernel's compiler flags are inspected
- **THEN** the last optimization flag among them is `-O2`, and they carry the board's `-mcpu`

### Requirement: No relaxed floating-point semantics
No target package and no kernel code SHALL be compiled with an option that relaxes IEEE floating-point semantics: `-Ofast`, `-ffast-math`, `-funsafe-math-optimizations`, `-ffinite-math-only`, `-fno-signed-zeros`, `-fno-trapping-math` or `-fassociative-math`.

#### Scenario: Check for relaxed floating point
- **WHEN** the compiler flags of the target packages and of the kernel of a board's build are inspected
- **THEN** none of the relaxing options is among them

### Requirement: LTO, mold, and gc-sections by default
Target packages SHALL use link-time optimization (LTO), the mold linker, and garbage collection of unused sections (gc-sections) by default. A package that fails to build with these options MUST opt out of the relevant option in its own build definition, rather than disabling it globally.

#### Scenario: Package incompatible with LTO
- **WHEN** a package fails to build under LTO
- **THEN** only that package disables LTO, the opt-out is recorded in its package definition or the corresponding patch, and all other packages still use LTO

### Requirement: Hardened packages
Target packages SHALL be compiled with the strong stack protector, as position-independent code linked into position-independent executables, and with `_FORTIFY_SOURCE=3`, and linked with full RELRO. The toolchain's fortify headers SHALL implement level 3, which also checks buffers whose size is known only at run time. Only a package that cannot be built so opts out, in its own Makefile. No program of the image SHALL be linked at a fixed address or have its code relocated.

#### Scenario: Check a package's hardening flags
- **WHEN** the compiler flags of a target package that has not opted out are inspected, as its own build evaluates them
- **THEN** the last stack protector option among them is `-fstack-protector-strong`, the last position-independence option `-fPIC`, the last `_FORTIFY_SOURCE` definition `-D_FORTIFY_SOURCE=3`, and they link with `-z now` and `-z relro`

#### Scenario: Check the toolchain's fortify headers
- **WHEN** the version of the fortify headers a board's build compiles against is read
- **THEN** it is 3 or later

#### Scenario: Read the image's programs
- **WHEN** the ELF header of every 64-bit ELF file of the root filesystem is read
- **THEN** no arm64 program is of the fixed-address type (`ET_EXEC`)

#### Scenario: Read the image's dynamic entries
- **WHEN** the dynamic entries of every 64-bit ELF file of the root filesystem are read
- **THEN** none marks relocations in a read-only segment (`DT_TEXTREL`, or `DF_TEXTREL` in `DT_FLAGS`)

### Requirement: Calls within a shared library bound at build time
Target packages SHALL be compiled with `-fno-semantic-interposition`, so that a shared library's calls of the functions it exports itself are bound, and may be inlined, at build time. Only a package that declares it needs interposition opts out. The toolchain's libraries and the kernel SHALL NOT be compiled with it: the C library keeps `malloc` and its siblings replaceable.

#### Scenario: Check a package's flags
- **WHEN** the compiler flags of a target package that has not opted out are inspected, as its own build evaluates them
- **THEN** they contain `-fno-semantic-interposition`

#### Scenario: Check the toolchain's and the kernel's flags
- **WHEN** the flags the toolchain was built with and the flags a board's build adds to the kernel's are inspected
- **THEN** neither contains `-fno-semantic-interposition`

### Requirement: Packed relative relocations
Every dynamically linked program and library of the image SHALL keep its relative relocations packed, in a RELR table, whether its package is written in C, Go or Rust. Only GCC's C++ library, which the toolchain's own build links, is exempt.

#### Scenario: Read the image's dynamic objects
- **WHEN** the dynamic section of every 64-bit ELF file of the root filesystem is read
- **THEN** every file whose RELA table holds relative relocations has a RELR table, but GCC's C++ library

### Requirement: Optimization through configuration only
All of the toolchain and optimization settings above SHALL be implemented through build configuration, and MUST NOT modify the upstream build system file that defines the default compiler flags (`include/target.mk`).

#### Scenario: Audit patch queue
- **WHEN** the files modified by the openwrt patch queue are listed
- **THEN** they do not include `include/target.mk`
