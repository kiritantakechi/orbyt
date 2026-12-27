# build/environment Specification

## Purpose
Define a reproducible Linux host build environment in which local development machines and CI runners execute identical `flake.lock`-pinned tools through uniform build entry points.

## Requirements

### Requirement: Pinned common host environment
The host build environment SHALL be defined by the repository's root Nix flake with all host tool versions pinned in `flake.lock`. Local builds and CI workflows MUST evaluate the exact same `flake.lock`.

#### Scenario: Local and CI tool versions match
- **WHEN** the Nix build environment is entered on a local Linux machine and in CI and each prints its host tool versions
- **THEN** the two version lists match identically

#### Scenario: Tool updates require a lock change
- **WHEN** a maintainer updates a host build tool version
- **THEN** the update takes effect only by modifying `flake.lock`, leaving an explicit version-controlled diff

### Requirement: Build only on Linux hosts
Firmware builds SHALL execute exclusively on Linux hosts. Invoking any source-fetching or compilation entry point on a non-Linux OS MUST fail immediately with an actionable message before creating directories or downloading files.

#### Scenario: Run directly on macOS
- **WHEN** any build entry point that fetches or compiles sources is invoked on macOS
- **THEN** the command exits nonzero immediately, instructs the user to run inside a Linux VM or CI, and creates no source or download directories

### Requirement: Common build entry points
The repository SHALL expose named entry points for at least source fetching, patch application, configuration generation, and full or incremental builds. Every entry point MUST abort immediately with a nonzero exit code if any substep fails, and MUST forward user arguments verbatim without word splitting or shell evaluation.

#### Scenario: Substep fails
- **WHEN** any substep inside a build entry point exits nonzero
- **THEN** the entry point exits nonzero immediately and runs no subsequent substeps

#### Scenario: Full build in one command
- **WHEN** the full-build entry point runs against an empty working directory
- **THEN** it executes source fetch, patch application, configuration generation, and compilation in order, producing both the firmware image and package repository

#### Scenario: An argument with a blank or a quote
- **WHEN** a build entry point receives an argument containing spaces, quotes, or shell metacharacters
- **THEN** the underlying command receives the exact single argument untouched, with zero shell command injection or splitting

### Requirement: Configurable build directory outside the repository
The build working directory—housing upstream checkouts, download caches, per-language compiler caches, and build outputs—SHALL be configurable and MUST reside outside the repository checkout so local hosts (such as macOS running a Linux VM) can place it on an external case-sensitive volume. Language compiler caches SHALL reside alongside the upstream checkout within the working directory so they survive source-tree resets.

#### Scenario: Build directory on an external volume
- **WHEN** a full build runs with `ORBYT_WORKDIR` pointed at an external volume
- **THEN** upstream sources, download caches, compiler caches, and output artifacts all stay on that volume while the repository working tree remains clean

#### Scenario: A new source tree
- **WHEN** the upstream source checkout is deleted, re-fetched, and rebuilt from identical inputs
- **THEN** the sibling compiler caches survive and serve cached compilation results to the new build

### Requirement: Unchanged files left as they were
Patch application and configuration generation SHALL preserve both the contents and modification timestamps (`mtime`) of every file they do not alter. If any patch in a series fails to apply cleanly, the upstream source tree MUST remain completely unchanged.

#### Scenario: Re-apply an unchanged series
- **WHEN** the patch stage is re-run with an unchanged `upstream.lock` and identical patch files
- **THEN** no file in the upstream source tree changes content or modification timestamp

#### Scenario: Change one patch
- **WHEN** a single patch file is modified and the patch stage re-runs
- **THEN** only files whose patched contents actually changed receive updated modification timestamps

#### Scenario: A patch that does not apply
- **WHEN** the patch stage runs with a series containing a conflicting patch
- **THEN** the command fails naming the conflicting patch and leaves every file in the upstream source tree untouched

### Requirement: Only what a change affects rebuilt
Re-running build entry points SHALL recompile only targets whose inputs changed and their reverse dependencies. Target compiler flags SHALL be tracked as explicit build inputs across toolchains and target packages so stale objects compiled with previous flags are never reused.

#### Scenario: Build again without changes
- **WHEN** a board is built twice consecutively without modifying sources, patches, or configuration seeds
- **THEN** the second run performs zero package preparation, configuration, or compilation steps, as confirmed by build-time and compiler-cache reports

#### Scenario: Change the compiler flags
- **WHEN** target compiler flags change and a board is rebuilt in the existing tree
- **THEN** toolchains and target packages recompile under the updated flags, as reflected in the toolchain stamp and build-time report

### Requirement: Packages compiled anew with a changed toolchain
Whenever any toolchain file or generic kernel header input changes, the toolchain SHALL be rebuilt and every board build SHALL recompile its target packages against the new toolchain so no artifacts built by a superseded toolchain persist.

#### Scenario: Change a toolchain patch
- **WHEN** a toolchain patch is added, edited, or removed and a board is rebuilt in the same working tree
- **THEN** the toolchain rebuilds first and subsequent builds of every board recompile all target packages against it

### Requirement: Build time report
Every host-stage and board firmware build SHALL record start and finish timestamps for each sub-stage and print a summary of the longest-running stages at completion, reporting each stage's share of total wall-clock duration and its solo execution time (time spent with no parallel stage active).

#### Scenario: Find what holds up a build
- **WHEN** a host-stage or board build finishes
- **THEN** standard output lists the slowest stages with their wall-clock percentage and solo duration, while preserving the complete timing log alongside build logs

### Requirement: No machine of one maintainer's
Repository scripts and documentation MUST NOT hardcode any developer-specific username, home path, mount point, or GitHub account/repository slug. Scripts SHALL derive the target repository from local git remotes or CI environment variables and host paths from explicit build configuration, failing with a clear error whenever the target repository cannot be determined.

#### Scenario: A fork's clone
- **WHEN** upgrade-drill baseline fetching runs inside a clone of a fork
- **THEN** it queries and downloads releases from that fork's repository rather than an upstream maintainer's repository
