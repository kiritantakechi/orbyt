# Spec Delta

## MODIFIED Requirements

### Requirement: One toolchain shared by the boards
All boards SHALL be built with the same toolchain: the cross toolchain for C and C++, and the Go and Rust toolchains that compile Go and Rust packages for the target. It SHALL be built once, from a configuration that carries no board's CPU flags, so that the C library it builds runs on every board. A board's CPU tuning SHALL apply only to the packages built for that board, Rust's standard library among them. A board's build MUST NOT compile any part of the toolchain.

#### Scenario: Toolchain free of board flags
- **WHEN** the flags the toolchain of a board's build was built with are inspected
- **THEN** they contain the `-mcpu` of no board, and they are the same for every board's build

#### Scenario: Boards share the toolchain
- **WHEN** two boards are built one after the other from the same tree
- **THEN** neither build compiles any part of the toolchain, and a build that does fails, naming what it compiled

## REMOVED Requirements

### Requirement: A toolchain built anew when it is not the configuration's
**Reason**: Its scenario "Keep the cross toolchain when Go or Rust fails" names a Rust toolchain built on the cross toolchain, which is gone: Rust is one of the host tools (upstream-rust D1).
**Migration**: "A toolchain built anew when it is not the one configured" holds the rest unchanged, without a Rust standard library in the toolchain's record.

## ADDED Requirements

### Requirement: A toolchain built anew when it is not the one configured
A build MUST refuse a toolchain that was built with a board's CPU flags. A toolchain built with other flags than the configuration's SHALL be built anew, and so SHALL a toolchain built in another host environment than the build's, with the host tools and host packages built in it, as CI's key names the environment too. A failed build of the Go toolchain SHALL keep the cross toolchain built before it.

#### Scenario: A toolchain built for a board
- **WHEN** a board's build starts on a toolchain that has no record of its flags, whose recorded flags hold a board's `-mcpu`, whose C library is not the one its record names, or that was built in another host environment
- **THEN** the build fails before building anything, and says to rebuild the toolchain

#### Scenario: Rebuild a changed toolchain
- **WHEN** the toolchain is built while its C library is not the one its record names, as after a board's build rebuilt it, while the configuration's flags differ from those recorded, or in another host environment than the one recorded
- **THEN** it is built anew from the board-neutral configuration, never recorded as it is; in another environment, the host tools and the host packages are built anew with it

#### Scenario: Keep the cross toolchain when Go fails
- **WHEN** the toolchain is built and the Go toolchain fails after the cross toolchain was built
- **THEN** the cross toolchain is recorded, and the next build of the toolchain keeps it and builds only what failed
