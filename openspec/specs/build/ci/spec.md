# build/ci Specification

## Purpose
Execute staged, reproducible firmware builds and tests automatically on GitHub-hosted runners for the public repository while guaranteeing that every released image and kernel-module repository originate from the exact same build.

## Requirements

### Requirement: Staged build within job time limits
CI SHALL split firmware builds into two stages. The host stage SHALL compile host tools and all target toolchains (C/C++ cross-toolchain, Rust, and Go) once across all boards. The firmware stage SHALL compile target packages and images once per board using those prebuilt toolchains and MUST NOT compile any toolchain component. Every job MUST complete within GitHub's 6-hour runner limit, targeting under 5 hours for operational headroom.

#### Scenario: Cold-cache build
- **WHEN** CI runs with empty caches
- **THEN** every job completes within 6 hours and produces both the firmware image and the package repository

#### Scenario: Toolchain cache hit
- **WHEN** no inputs affecting the host stage have changed
- **THEN** the host stage restores its cached archive directly, and each board's firmware job builds in a fresh checkout using the restored toolchains without compiling any toolchain component

### Requirement: Host stage cache keyed on the sources it builds
The host-stage cache key SHALL depend strictly on inputs affecting host tools and toolchains. Among source trees, it SHALL hash the patched contents of:
- `openwrt` `tools/` and `toolchain/`;
- `openwrt` generic kernel headers and metadata consumed by the toolchain;
- `openwrt` top-level build definitions (`rules.mk`, `include/`, and `scripts/`) included by host/toolchain makefiles and pinning Rust;
- the Go toolchain package directory in the `packages` feed.

#### Scenario: Only the packages feed updated
- **WHEN** the `packages` feed SHA in `upstream.lock` changes without altering its Go package directory
- **THEN** the host-stage cache still hits

#### Scenario: Toolchain inputs change
- **WHEN** `openwrt` `tools/` or `toolchain/`, generic kernel files, or the `packages` feed Go directory changes
- **THEN** the host-stage cache key invalidates and triggers a rebuild

#### Scenario: A build file of OpenWrt changes
- **WHEN** a file under `openwrt` `include/` or `scripts/` changes while all other host-stage key inputs remain unchanged
- **THEN** the host-stage cache key invalidates and triggers a rebuild

### Requirement: Host stage cache keyed on its target and configuration
In addition to its source inputs, the host-stage cache key SHALL depend strictly on:
- target and subtarget makefile definitions selected by supported boards (architecture, CPU family, feature flags, and kernel version);
- effective Kconfig symbol assignments in the board-neutral configuration (ignoring comments);
- the pinned Nix host build environment;
- the scripts that build and archive the host stage.

#### Scenario: Kernel version of the target changes
- **WHEN** the shared target selects a different kernel major/minor version without other host-key changes
- **THEN** the host-stage cache key invalidates and triggers a rebuild

#### Scenario: A device added to the target
- **WHEN** an unrelated device definition is added to the upstream target without changing other host-key inputs
- **THEN** the host-stage cache still hits

#### Scenario: A comment of a seed changes
- **WHEN** only comments in a configuration seed change without altering effective symbol values
- **THEN** the host-stage cache still hits

### Requirement: Main's toolchains kept in the registry
Runs on `main` SHALL publish any newly built or restored toolchain archive absent from the repository's OCI package registry under its host cache key, accompanied by a GitHub build provenance attestation. Registry write permission SHALL be restricted to a dedicated non-building publishing job.

#### Scenario: Who publishes
- **WHEN** workflow job permissions and steps are inspected
- **THEN** only one dedicated job holds registry write access; it runs solely on `main` pushes, executes no build steps, verifies/attests the host-stage archive, and pushes it under its cache key linked to the repository

### Requirement: A lost toolchain taken from the registry
Whenever the GitHub Actions cache misses a toolchain archive for the active key—either in the host stage or after mid-run eviction in a firmware job—the job SHALL pull that archive from the package registry if attested by `main`'s build workflow. The host stage SHALL compile toolchains from scratch only when neither the Actions cache nor an attested registry artifact exists for that key.

#### Scenario: The cache lost main's toolchain
- **WHEN** the Actions cache misses the active toolchain key, but `main` previously published and attested an archive under that key
- **THEN** the host stage downloads and verifies the registry archive without rebuilding toolchains and stages it for downstream firmware jobs

#### Scenario: An archive without main's attestation
- **WHEN** the registry holds an archive for the active key that lacks a valid provenance attestation from `main`'s build workflow
- **THEN** the host stage rejects the unverified archive, logs a warning, and builds the toolchain from source

#### Scenario: A key the registry lacks
- **WHEN** neither the Actions cache nor the registry contains an archive for the active toolchain key
- **THEN** the host stage compiles the toolchain from source

### Requirement: A compiler cache for each stage
Each build stage (the host stage and each board's firmware stage) SHALL maintain dedicated compiler caches for C/C++, Go, and Rust. Before saving, each stage SHALL prune entries unused during its latest build so combined caches across all stages stay within the repository's cache quota.

#### Scenario: Rebuild from warm compiler caches
- **WHEN** a stage recompiles previously built sources with its compiler cache restored
- **THEN** C, C++, Go, and Rust compilations of unchanged sources hit the cache, with misses limited to newly generated files

#### Scenario: One compiler cache per stage
- **WHEN** cache cleanup finishes at the end of a CI run
- **THEN** the ref retains at most one compiler cache for the host stage and one per board, each containing only entries used by the latest build

#### Scenario: Stage names with a hyphen
- **WHEN** a ref holds compiler caches for prefix-overlapping stage names such as `r6s` and `r6s-plus` during cache pruning
- **THEN** pruning matches stage names exactly and preserves the newest cache for both stages

### Requirement: Every file that names a source in the key
The source-download cache key SHALL hash every repository file declaring external source archives fetched during the build—`upstream.lock`, upstream patch series, `feed/` package makefiles and patches, and `crates/Cargo.lock`—so a cache hit guarantees all required tarballs and crates are present.

#### Scenario: A source moved
- **WHEN** a commit modifies any file declaring a fetched upstream archive or crate
- **THEN** the download cache key changes, whereas edits to non-fetch files under `feed/` preserve the existing key

### Requirement: Caches deleted by a current run alone
Only a workflow run whose commit remains current for its ref—using the currency check defined in `release/publishing`—SHALL prune older caches on that ref. Any run superseded by a newer build-triggering commit on the same ref (including manual re-runs of older commits) MUST NOT delete caches.

#### Scenario: A re-run of a superseded run
- **WHEN** a manual re-run of an older commit finishes after a newer build-triggering run on the same ref has already pruned caches
- **THEN** every cache retained by the newer run remains intact and the older re-run logs that pruning belongs to the newer commit

### Requirement: Build all kmods
The firmware stage SHALL build all kernel module (`kmod-*`) packages and publish them in that build's package repository, excluding modules whose underlying kernel Kconfig symbols are all disabled (which OpenWrt would otherwise package empty). Empty `kmod-*` packages MUST NOT appear in the package repository, and selecting an empty module for inclusion in the base rootfs image MUST fail the build.

#### Scenario: Repository contains all kmods
- **WHEN** a board's firmware stage finishes
- **THEN** the output package repository contains every non-empty `kmod-*` package for that target, each carrying a kernel `vermagic` matching the built kernel image

#### Scenario: A module the kernel lacks
- **WHEN** a build selects a `kmod-*` package whose backing kernel symbols are all disabled
- **THEN** the build fails naming the module if selected into the rootfs image, or omits the empty package from the repository and package index if built only as a standalone module (`=m`)

### Requirement: A weekly build under UBSan
A dedicated weekly workflow SHALL build every board from `main` under the `ubsan` profile (reusing the `ci` profile toolchain) and run all emulator system-test suites by invoking the shared build stages. UBSan runs MUST NOT save or prune compiler caches, run release image audits, sign or publish artifacts, or emit required branch-protection check names, and MUST neither cancel nor be cancelled by `ci` profile runs.

#### Scenario: The weekly run
- **WHEN** the scheduled UBSan workflow triggers
- **THEN** every board builds with the `ubsan` profile atop the `ci` toolchain and executes the full emulator system-test matrix

#### Scenario: Nothing kept from a ubsan run
- **WHEN** a workflow run executes under the `ubsan` profile
- **THEN** it saves no compiler caches, prunes no caches, skips release audits, and neither signs nor publishes artifacts

#### Scenario: The weekly run and a push to main
- **WHEN** a commit is pushed to `main` while a weekly UBSan run is in progress
- **THEN** both runs continue concurrently without cancelling each other

#### Scenario: A ubsan run on a pull request's branch
- **WHEN** the UBSan workflow is manually dispatched on an open pull request branch
- **THEN** it emits no `upgrade-drill` check run, leaving that required status check solely to the pull request's standard build workflow

### Requirement: Image and kmods under one manifest
Every firmware build SHALL emit a JSON manifest recording the target board and OpenWrt device ID, build run ID, `upstream.lock` SHA-256 digest, source git commit SHA, kernel `vermagic`, and SHA-256 checksum of every output artifact by relative path (firmware images, package indexes, and `.apk` packages). Downstream signing and release stages MUST consume the image and package repository together as one atomic unit.

#### Scenario: Complete manifest
- **WHEN** a firmware build succeeds
- **THEN** its output includes the build manifest naming the board and device, listing every produced artifact with its SHA-256 checksum, and recording a `vermagic` matching both the kernel image and `kmod-*` packages

### Requirement: A changed working tree marked in the manifest
If the git working tree differs from `HEAD` during a build—including tracked modifications or non-ignored untracked files—the build manifest SHALL mark the recorded source commit as dirty.

#### Scenario: A file not committed
- **WHEN** a build runs in a working tree whose only difference from `HEAD` is an unignored untracked file
- **THEN** the emitted manifest marks the recorded commit as dirty

### Requirement: Build stages need no secrets
Public host and firmware build stages MUST NOT depend on any repository secret and MUST NOT hold permissions or environment access to release signing keys.

#### Scenario: CI runs in a fork
- **WHEN** the build workflow runs in an unprivileged fork with zero configured secrets
- **THEN** both build stages succeed and emit complete unsigned build artifacts

### Requirement: Main's caches kept while branches run
Caches created on `main` SHALL remain protected from eviction by non-default branch runs. A branch run SHALL save download or compiler caches only when existing caches plus all caches concurrently savable by that run fit within the repository's cache quota; otherwise it SHALL skip saving them without failing. Branch runs SHALL always save their host-stage toolchain archive, and SHALL save a download cache only after all downloads succeed.

#### Scenario: A branch runs while main's caches fill the quota
- **WHEN** a feature-branch build exceeds remaining cache headroom alongside `main`'s caches
- **THEN** all `main` caches remain untouched, the branch saves its toolchain archive plus only those caches that fit within headroom, and firmware jobs succeed using restored caches

#### Scenario: A job that fails before its downloads end
- **WHEN** a firmware job fails before completing source downloads
- **THEN** no partial download cache is saved

#### Scenario: Room for the jobs that save at once
- **WHEN** remaining cache quota can fit one board's compiler cache but not all concurrent board jobs in a branch run
- **THEN** none of the branch's board jobs saves a compiler cache

### Requirement: Caches of ended branches deleted
Each completed default-branch build run SHALL delete caches belonging to merged or deleted branches and closed pull requests.

#### Scenario: A merged branch
- **WHEN** a feature branch holding CI caches is merged and the next default-branch run finishes
- **THEN** no caches remain on the merged branch's ref

#### Scenario: A closed pull request
- **WHEN** a pull request holding CI caches is closed and the next default-branch run finishes
- **THEN** no caches remain on that pull request's ref

### Requirement: System tests within job time limits
CI SHALL execute every board's emulator system tests against each applicable proxy backend: `sing-box` for all modules except `honk`-specific ones, plus `honk` for proxy datapath, DNS, engine, service-routing, and data-disk integration modules. Tests SHALL be partitioned in one shared suite definition (used identically by CI and local runs) so each suite job finishes inside the runner timeout with at least a `1.8x` slowdown margin.

#### Scenario: Every test in one job
- **WHEN** all configured test suites are evaluated together
- **THEN** each system-test module appears in exactly one suite per applicable proxy backend and zero suites for non-applicable backends

#### Scenario: The proxy's tests against each backend
- **WHEN** `honk` suites are compared against `sing-box` suites
- **THEN** every backend-agnostic proxy test module appears in one `honk` suite and one `sing-box` suite

### Requirement: Workflows cancel only their own superseded runs
A workflow run SHALL cancel only older in-progress or approval-pending runs of the same workflow on the same git ref that were superseded by a newer commit, and MUST NOT cancel any run already executing its Release publish job. Re-running an older commit MUST NOT cancel a newer run, and scheduled weekly audits and push builds MUST NOT cancel each other.

#### Scenario: Re-run of an older run
- **WHEN** an older build workflow run is manually re-run while a newer commit's run on the same ref is active
- **THEN** the newer run continues uninterrupted

#### Scenario: Weekly audit and a push
- **WHEN** a commit is pushed to the default branch while the weekly audit workflow is running
- **THEN** both runs continue concurrently

#### Scenario: A run that publishes
- **WHEN** a push to `main` arrives while one older run is publishing its GitHub Release and a second older run is waiting for signing approval
- **THEN** the publishing run finishes uninterrupted while the approval-waiting run is cancelled

### Requirement: Documents that tests read run the tests
Modifying any documentation file read by system tests SHALL trigger the full build-and-test workflow, whereas commits modifying only unread documentation or specifications SHALL skip the full build workflow.

#### Scenario: A document a test reads
- **WHEN** a commit modifies only a documentation file inspected by system tests
- **THEN** the build workflow triggers for that commit

#### Scenario: A document no test reads
- **WHEN** a commit modifies only documentation files that no system test reads
- **THEN** the build workflow does not trigger

### Requirement: One pinned Nix in every job
Every workflow job that uses Nix SHALL install it through a single composite action pinning the upstream Nix installer action to an immutable commit SHA with a fixed Nix version and verified installer checksum, ensuring build and signing jobs execute an identical, verified Nix binary.

#### Scenario: Installer of every job
- **WHEN** all workflow jobs are inspected
- **THEN** every Nix-enabled job uses the shared composite action pinned by commit SHA without overriding installer URLs or versions

### Requirement: Every action pinned to a commit
Every external GitHub Action referenced across workflows and local composite actions SHALL be pinned to a full 40-character commit SHA accompanied by a version comment so mutable upstream tags cannot alter CI execution. Dependabot SHALL check all workflows and local actions weekly with a minimum 7-day release-age cooldown.

#### Scenario: Actions the workflows use
- **WHEN** workflows, local composite actions, and `.github/dependabot.yml` are inspected
- **THEN** every third-party action uses a 40-character commit SHA with a release version comment, and Dependabot monitors `.github/workflows` and every `.github/actions/*` directory with at least a 7-day cooldown

### Requirement: The locks proposed weekly
Dependabot SHALL open grouped weekly pull requests updating `flake.lock`, `tests/uv.lock`, and `crates/Cargo.lock`, enforcing at least a 7-day release-age cooldown on new versions. `upstream.lock` SHALL be updated exclusively by the weekly upstream bump workflow (`release/upstream-bump`).

#### Scenario: Dependabot's updates of the locks
- **WHEN** `.github/dependabot.yml` is inspected
- **THEN** it monitors the root Nix flake, `tests/`, and `crates/` weekly, grouping dependencies per ecosystem with a cooldown of at least seven days

### Requirement: No credential left in a checkout
Every repository checkout step in CI SHALL set `persist-credentials: false` without passing custom tokens so build scripts, compiler hooks, and tests cannot read credentials from `.git/config`. Any step that pushes or calls authenticated APIs SHALL receive a scoped token solely on that step.

#### Scenario: Checkouts of the workflows
- **WHEN** all `actions/checkout` steps across workflows are inspected
- **THEN** every checkout sets `persist-credentials: false` and omits custom `token` inputs

### Requirement: The workflows run recipes
Workflow steps SHALL invoke `just` recipes or SHA-pinned actions—except pre-Nix runner disk setup and the isolated `sign` job, which invokes pinned signing binaries directly (`release/signing`). Policy decisions (board signing eligibility, upgrade-drill gate evaluation, and bump PR creation) SHALL reside in standalone scripts testable outside CI, and path filters plus cache-key inputs SHALL each have one shared source of truth.

#### Scenario: The drill check's decision
- **WHEN** unit tests invoke the drill-gate script across all combinations of system-test, signing, and upgrade-drill outcomes for pushes and pull requests
- **THEN** the gate passes strictly when system tests and all upgrade drills succeeded—or, on branch pushes only, when signing (and therefore upgrade drills) was skipped

### Requirement: The workflows' variables named for the project
Workflow-wide and job-wide environment variables exported to steps (including the active build profile) SHALL use the `ORBYT_` prefix so they never collide with upstream build variables such as OpenWrt's `PROFILE`.

#### Scenario: The run's profile in a variable of its own
- **WHEN** a workflow exports the active build profile to job steps
- **THEN** it uses an `ORBYT_`-prefixed variable so OpenWrt's `PROFILE` environment variable remains free to select target board devices

### Requirement: The emulator built once per run
The custom QEMU emulator and any other test binary absent from public Nix binary caches SHALL be built at most once per workflow run during the host stage (or skipped entirely on cache hit). Downstream system-test and upgrade-drill jobs SHALL restore that prebuilt binary archive without fetching sources or recompiling it.

#### Scenario: A run's test jobs
- **WHEN** system-test and upgrade-drill jobs start
- **THEN** each restores the emulator archive produced or cached by the host stage without compiling QEMU

#### Scenario: A tool that no binary cache holds
- **WHEN** the test environment depends on a tool compiled from custom or patched sources
- **THEN** the host-stage emulator archive bundles that binary unless every job's base Nix shell already provides it from cache

### Requirement: The tests' environment cached whole
Any job that misses the `tests/uv.lock`-keyed Python environment cache SHALL build the complete `uv` virtual environment and save it to cache before running checks or tests. If environment creation fails, the job MUST NOT save a partial cache entry under that immutable key.

#### Scenario: An environment that does not build
- **WHEN** a job encounters a Python cache miss and `uv` environment synchronization fails
- **THEN** the job fails immediately without saving any cache entry under the lockfile key

### Requirement: The work volume only where a job makes it
Only workflow jobs that run the runner-preparation action to provision the dedicated work volume SHALL export `ORBYT_WORKDIR` and `ORBYT_TESTDIR`. Lightweight jobs that skip runner preparation (such as signing and publishing) SHALL use the runner's standard temporary directory for scratch files.

#### Scenario: A job that does not prepare its runner
- **WHEN** workflow environment blocks and job definitions are inspected
- **THEN** `ORBYT_WORKDIR` and `ORBYT_TESTDIR` are set exclusively on jobs that prepare the work volume and never at workflow-global scope
