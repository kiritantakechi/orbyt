# build/boards Specification

## Purpose
Define each supported board once as structured data under `boards/` and build, test, and release every board from a single shared source tree so adding a board requires only adding its board description and U-Boot fragment.

## Requirements

### Requirement: A board's facts in its description
Every board-specific property SHALL be declared once in that board's JSON description under `boards/`:
- OpenWrt device identifier, board name, and SoC;
- target CPU tuning;
- U-Boot variant and target environment build directory;
- boot storage device and media type (SD card or eMMC);
- network interfaces with their assigned roles and kernel drivers;
- emulator CPU model, core count, memory size, boot disk type, and network interfaces.

#### Scenario: A malformed description
- **WHEN** a board description omits a required field or gives a field an invalid type
- **THEN** the code-standard checks fail and report both the board and the offending field

### Requirement: Boards named in their descriptions alone
Build scripts, bootloader integration, emulation, tests, CI workflows, and release tooling SHALL derive all board-specific parameters from `boards/`. Aside from `boards/`, per-board U-Boot fragments, and build/release test fixtures under `tests/fixtures`, no script, configuration seed, package, patch, or test SHALL hardcode a board identifier; documentation and specifications MAY reference board names directly.

#### Scenario: No board named outside its description
- **WHEN** scripts, configuration seeds, packages, patches, and tests are searched for supported OpenWrt device IDs, board names, and SoC identifiers
- **THEN** matches appear only in `boards/`, per-board U-Boot fragments, and `tests/fixtures`

### Requirement: Supported boards
The project SHALL support two boards:
- FriendlyElec NanoPi R4S (`RK3399`, booting from SD card);
- FriendlyElec NanoPi R6S (`RK3588S`, booting from eMMC).

Every supported board SHALL be built, tested in the emulator, upgrade-drilled, and published on every full run of the build workflow; no supported board MAY be omitted.

#### Scenario: Every board goes through the pipeline
- **WHEN** the build workflow definition is inspected
- **THEN** the firmware, system-test, and upgrade-drill jobs execute for every board in `boards/`, and the publish job requires the complete asset set from each board

### Requirement: One build per board from one tree
Each board SHALL be configured, built, and tested by board name and profile (`just config`, `just build`, and `just test`). Within a shared source tree, each board SHALL use isolated build, staging, and output directories so building one board neither rebuilds nor overwrites another board's state. Final build artifacts SHALL be written to `out/<board>/<profile>`.

#### Scenario: Two boards in one tree
- **WHEN** one board is built followed by a second board in the same source tree
- **THEN** the second build uses separate build, staging, and output directories while leaving the first board's artifacts and build objects intact

#### Scenario: Build an unknown board
- **WHEN** a build is invoked for a board name with no description under `boards/`
- **THEN** the command fails before configuration and lists the valid board names

### Requirement: One toolchain shared by the boards
All boards SHALL share a single toolchain comprising the C/C++ cross-toolchain plus the Go and Rust target toolchains. The toolchain SHALL be built once from a board-neutral configuration without board-specific CPU flags so its target C library runs on every supported board. Per-board CPU tuning SHALL apply only when compiling target packages for that board (including Rust's target standard library). Board firmware builds MUST NOT compile any toolchain component.

#### Scenario: Toolchain free of board flags
- **WHEN** the compiler flags recorded for the toolchain used by a board build are inspected
- **THEN** they contain no board-specific `-mcpu` flag and are identical across all boards

#### Scenario: Boards share the toolchain
- **WHEN** two boards are built sequentially from the same source tree
- **THEN** neither board build compiles any toolchain component, and any attempt to compile one fails the build naming the component

### Requirement: A toolchain built anew when it is not the one configured
A board build MUST reject any toolchain compiled with board-specific CPU flags. When the recorded toolchain flags differ from the board-neutral configuration, or when the host environment differs from the recorded build environment (matching CI's host cache key), the toolchain SHALL be rebuilt cleanly—along with host tools and host packages whenever the host environment changed. If the Go toolchain build fails, the previously built C/C++ cross-toolchain SHALL be preserved.

#### Scenario: A toolchain built for a board
- **WHEN** a board build starts against a toolchain lacking flag metadata, carrying a board-specific `-mcpu`, mismatched against its recorded C library, or built in a different host environment
- **THEN** the build fails before compiling targets and instructs the user to rebuild the toolchain

#### Scenario: Rebuild a changed toolchain
- **WHEN** a toolchain build runs after the C library diverged from its recorded metadata, after board-neutral compiler flags changed, or inside a new host environment
- **THEN** the toolchain is rebuilt from the board-neutral configuration rather than re-recording stale artifacts, and host tools and host packages are also rebuilt if the host environment changed

#### Scenario: Keep the cross toolchain when Go fails
- **WHEN** the Go stage fails after the C/C++ cross-toolchain finishes building
- **THEN** the completed cross-toolchain remains recorded so a subsequent toolchain build reuses it and retries only the failed stage

### Requirement: A toolchain kept while its inputs are the tree's
Builds MUST retain an existing cross-toolchain across all build profiles and parallel `make` invocations while the tree's toolchain inputs remain unchanged. Each board's build directories SHALL record the toolchain stamp they were compiled with and SHALL be rebuilt when—and only when—that stamp differs from the active toolchain.

#### Scenario: Keep the toolchain in buildbot mode
- **WHEN** a toolchain built under another profile is reused by a `release` profile build running in OpenWrt buildbot mode
- **THEN** the toolchain stamp hashes the tree's toolchain inputs consistently across profiles, preserving both the toolchain and matching board build directories

#### Scenario: Check the version from parallel makes
- **WHEN** parallel `make` processes check the toolchain input stamp concurrently
- **THEN** none deletes a toolchain whose stamp matches the current tree inputs, while a mismatched toolchain is still removed

#### Scenario: Keep each board's build with its toolchain
- **WHEN** a board build starts after a toolchain step ran for any profile, for the board-neutral configuration, or for another board
- **THEN** the board's build and staging directories are reused if their recorded toolchain matches the active toolchain and rebuilt only on mismatch, leaving other boards' directories untouched

### Requirement: U-Boot configured without asking
Target-board and emulator U-Boot builds SHALL merge their configuration fragments non-interactively without prompting on standard input. Numeric Kconfig symbols introduced without an upstream default SHALL resolve to `0` (matching Linux Kconfig behavior) unless overridden by a later fragment, and neither fragment merging nor subsequent configuration targets SHALL block waiting for interactive input.

#### Scenario: A fragment leaves a question for the next
- **WHEN** an earlier fragment enables a numeric Kconfig symbol lacking a default (such as a redundant flash environment offset) before a later fragment overrides it
- **THEN** fragment merging completes within one minute defaulting the symbol to `0`, non-interactive `oldconfig` makes no further changes, and a later fragment's setting overrides `0`
