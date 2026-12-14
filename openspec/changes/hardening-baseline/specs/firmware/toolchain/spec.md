# Spec Delta

## ADDED Requirements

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
