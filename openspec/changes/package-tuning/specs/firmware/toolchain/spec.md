# Spec Delta

## ADDED Requirements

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
