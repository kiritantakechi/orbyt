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

### Requirement: Optimization through configuration only
All of the toolchain and optimization settings above SHALL be implemented through build configuration, and MUST NOT modify the upstream build system file that defines the default compiler flags (`include/target.mk`).

#### Scenario: Audit patch queue
- **WHEN** the files modified by the openwrt patch queue are listed
- **THEN** they do not include `include/target.mk`
