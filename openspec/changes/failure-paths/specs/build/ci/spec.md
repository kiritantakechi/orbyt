# Spec Delta

## MODIFIED Requirements

### Requirement: Build all kmods
The firmware stage SHALL build all kernel module packages and place them in the package repository produced by the same build, but for the modules of which the built kernel has nothing, none of their symbols being on: OpenWrt packs these empty. An empty one SHALL NOT be in the repository, and one that the image selects SHALL fail the build.

#### Scenario: Repository contains all kmods
- **WHEN** the firmware stage completes
- **THEN** the package repository contains every `kmod-*` package this build can produce, and the kernel version identifier they depend on matches the image kernel

#### Scenario: A module the kernel lacks
- **WHEN** a build selects a kernel module of which the built kernel has nothing
- **THEN** the build fails and names it when it is the image's, and leaves its package out of the repository and its index when it is the repository's alone

### Requirement: The locks proposed weekly
Dependabot SHALL propose, once a week and each in one pull request, newer inputs of the flake (`flake.lock`), newer packages of the tests (`tests/uv.lock`) and newer crates of the daemons (`crates/Cargo.lock`), as for the actions, each at least seven days old. `upstream.lock` SHALL move by the weekly bump alone (release/upstream-bump).

#### Scenario: Dependabot's updates of the locks
- **WHEN** Dependabot's configuration is inspected
- **THEN** it watches the flake at the repository's root, the tests' project in `tests/` and the workspace in `crates/`, weekly, every dependency of each in one group, with a cooldown of at least seven days

### Requirement: Workflows cancel only their own superseded runs
A run of a workflow SHALL cancel only the runs of the same workflow on the same ref that a newer commit superseded, those that wait for an approval among them, but not one that is publishing its Release. A re-run of an older run MUST NOT cancel a newer one, and the weekly audit and a run for a push MUST NOT cancel each other.

#### Scenario: Re-run of an older run
- **WHEN** a job of an older run of the build workflow is re-run while a newer run of the same ref is in progress
- **THEN** the newer run goes on

#### Scenario: Weekly audit and a push
- **WHEN** a push to the default branch comes while the weekly audit runs
- **THEN** both runs go on

#### Scenario: A run that publishes
- **WHEN** a push to the default branch comes while one older run of it publishes its Release and another waits for its signing to be approved
- **THEN** the one that publishes goes on, and the other is cancelled

### Requirement: The emulator built once per run
The tests' emulator, and with it every other tool of theirs that no public binary cache holds, SHALL be built at most once per run, in its host stage, and not at all when the repository's cache already holds the build of the same inputs. Every job that tests in the emulator SHALL take that build instead of building it again, and SHALL fetch no source of it.

#### Scenario: A run's test jobs
- **WHEN** a run's system-test and drill jobs start
- **THEN** each gets the emulator the host stage built or restored, and none compiles it

#### Scenario: A tool that no binary cache holds
- **WHEN** the test environment takes a tool that this repository builds from a source or a patch of its own choice
- **THEN** the emulator that the host stage packs has it, unless the shell of every job has it already

## ADDED Requirements

### Requirement: Every file that names a source in the key
The download cache's key SHALL cover every file of the repository that names a source the build fetches: `upstream.lock`, the patches to its trees, the feed's makefiles and patches, and the crates' lockfile, so that no run finds, under the key of its sources, a cache without them.

#### Scenario: A source moved
- **WHEN** a commit changes a file that names a source the build fetches
- **THEN** the download cache's key changes; a change of the feed's other files keeps it

### Requirement: The tests' environment cached whole
A job that finds no cache of the tests' Python environment under its lock's key SHALL build the environment and save the cache before it does anything else with it. It SHALL save none when the environment did not build, as a cache under a key is never written again.

#### Scenario: An environment that does not build
- **WHEN** a job that found no cache cannot build the environment of the tests' lock
- **THEN** it fails there, and saves no cache under the lock's key
