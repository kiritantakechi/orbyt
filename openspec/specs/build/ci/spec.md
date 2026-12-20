# build/ci Specification

## Purpose
Run the full build automatically, in stages, on GitHub-hosted runners for the public repository, and ensure that the released image and kmod repository come from the same build.

## Requirements

### Requirement: Staged build within job time limits
CI SHALL split the build into two stages. The host stage SHALL build, once for every board, the host tools and every toolchain the firmware needs: the cross toolchain, and the Go and Rust host toolchains. The firmware stage SHALL build a board's target code on them, once per board, and MUST NOT compile any of them. Each job MUST finish within the 6-hour limit of GitHub-hosted runners, with 5 hours as an internal target to leave headroom.

#### Scenario: Cold-cache build
- **WHEN** CI runs with no cache at all
- **THEN** all jobs finish within 6 hours and produce the firmware image and the package repository

#### Scenario: Toolchain cache hit
- **WHEN** none of the inputs that affect the host stage have changed
- **THEN** the host stage reuses its cache directly, and each firmware job, in its own fresh checkout, builds on the restored toolchains without compiling any part of them

### Requirement: Host stage cache keyed on the sources it builds
The host stage's cache key SHALL be determined only by the inputs that affect what it builds. Of the sources, these are the contents, as patched, of:
- the tools and toolchain directories of the openwrt repository;
- its generic kernel files, from which the toolchain's kernel headers come;
- its build files and build scripts (`rules.mk`, `include/` and `scripts/`), which the host tools' and the toolchain's makefiles include and run;
- the Go and Rust directories of the packages feed.

#### Scenario: Only the packages feed updated
- **WHEN** the packages feed's SHA in `upstream.lock` changes, but not its Go or Rust directories
- **THEN** the host stage's cache still hits

#### Scenario: Toolchain inputs change
- **WHEN** the tools or toolchain directories of the openwrt repository, its generic kernel files, or the Go or Rust directories of the packages feed, change
- **THEN** the host stage's cache is invalidated and rebuilt

#### Scenario: A build file of OpenWrt changes
- **WHEN** a file of the openwrt repository's `include/` or `scripts/` changes, and nothing else of the key's inputs changes
- **THEN** the host stage's cache is invalidated and rebuilt

### Requirement: Host stage cache keyed on its target and configuration
Beside the sources it builds, the host stage's cache key SHALL be determined only by:
- the definition of the target and subtarget the boards select: the makefiles that name their architecture, CPU type, features and kernel version;
- the options of the board-neutral configuration, set or not set, and not its comments;
- the build environment;
- the scripts that build and pack the stage.

#### Scenario: Kernel version of the target changes
- **WHEN** the boards' target selects another kernel version, and nothing else of the key's inputs changes
- **THEN** the host stage's cache is invalidated and rebuilt

#### Scenario: A device added to the target
- **WHEN** the boards' target gains a device, and nothing else of the key's inputs changes
- **THEN** the host stage's cache still hits

#### Scenario: A comment of a seed changes
- **WHEN** a seed's comment changes, and nothing else of the key's inputs changes
- **THEN** the host stage's cache still hits

### Requirement: Main's toolchains kept in the registry
Main's runs SHALL keep each toolchain archive they build or restore, which the registry does not hold yet, in the repository's package registry under its key, attested by the run. Only a job that builds nothing SHALL be able to write to the registry.

#### Scenario: Who publishes
- **WHEN** the workflows' jobs are inspected
- **THEN** one job alone may write to the registry; it runs on main's pushes, builds nothing, and publishes the archive the host stage handed it after attesting it, under its key, linked to the repository

### Requirement: A lost toolchain taken from the registry
A host stage whose cache lacks the toolchain of its key, and a firmware job whose cache lost it, SHALL take it from the registry when main's run of the build workflow attested it. The host stage SHALL build the toolchain only when the registry holds none so attested.

#### Scenario: The cache lost main's toolchain
- **WHEN** a run's cache holds no toolchain of its key, and main's run published and attested it
- **THEN** the host stage takes the registry's archive, builds no toolchain, and saves it for the run's firmware jobs

#### Scenario: An archive without main's attestation
- **WHEN** the registry holds an archive under the key that main's run of the build workflow did not attest
- **THEN** the host stage leaves it, says so on the run, and builds the toolchain

#### Scenario: A key the registry lacks
- **WHEN** neither the cache nor the registry holds the toolchain of the run's key
- **THEN** the host stage builds it

### Requirement: A compiler cache for each stage
Every stage SHALL keep a compiler cache for each language it compiles: C and C++, Go, and Rust. Each stage's compiler cache SHALL hold only what that stage's latest build used, so that the caches of all stages fit the repository's cache quota.

#### Scenario: Rebuild from warm compiler caches
- **WHEN** a stage builds sources it has built before, with its compiler cache restored
- **THEN** the caches serve every C, C++, Go and Rust compilation of a source the stage has compiled before, and each language's report shows misses only for sources the build generates anew

#### Scenario: One compiler cache per stage
- **WHEN** a CI run's caches have been pruned
- **THEN** the ref holds one compiler cache for the host stage and one for each board, each holding no entry its stage's latest build left unused

#### Scenario: Stage names with a hyphen
- **WHEN** a ref holds compiler caches of the stages `r6s` and `r6s-plus`, and its caches are pruned
- **THEN** the newest compiler cache of each stage stays

### Requirement: Caches deleted by a current run alone
Only a run whose commit is current for its ref, as publishing reads it (release/publishing), SHALL delete the ref's caches: a run of a commit its ref has moved past by a change to a file the build workflow runs for, a re-run among them, MUST NOT delete any cache.

#### Scenario: A re-run of a superseded run
- **WHEN** a re-run of an older run of a ref ends after the newer run of that ref, whose commit changes a file the build workflow runs for, has pruned the ref's caches
- **THEN** every cache the newer run left is still there, and the re-run says that the newer run prunes

### Requirement: Build all kmods
The firmware stage SHALL build all kernel module packages and place them in the package repository produced by the same build.

#### Scenario: Repository contains all kmods
- **WHEN** the firmware stage completes
- **THEN** the package repository contains every `kmod-*` package this build can produce, and the kernel version identifier they depend on matches the image kernel

### Requirement: A weekly build under UBSan
Every week CI SHALL build every board from main with the `ubsan` profile, on the toolchain of the `ci` profile, and run every system test suite on each build. Such a run SHALL save no compiler cache, prune no cache, audit no image, sign, drill and publish nothing, and report its drill check under a name other than the check main's rules require, and it SHALL neither cancel a run of the `ci` profile nor be cancelled by one.

#### Scenario: The weekly run
- **WHEN** the build workflow's schedule starts a run
- **THEN** every board is built with the `ubsan` profile on the `ci` profile's toolchain, and every system test suite runs on its build

#### Scenario: Nothing kept from a ubsan run
- **WHEN** a run builds the `ubsan` profile
- **THEN** it saves no compiler cache, prunes no cache, audits no image, and signs, drills and publishes nothing

#### Scenario: The weekly run and a push to main
- **WHEN** main is pushed while the weekly run builds
- **THEN** neither run cancels the other

#### Scenario: A ubsan run on a pull request's branch
- **WHEN** a run of the `ubsan` profile is dispatched on the branch of a pull request
- **THEN** its drill check bears a name of its own, and the pull request's `upgrade-drill` is reported by the pull request's own run alone

### Requirement: Image and kmods under one manifest
Each build SHALL output a manifest that records at least: the board it was built for and its OpenWrt device, the build run identifier, the hash of `upstream.lock`, the commit of this repository it was built from, the kernel version identifier (vermagic), and the checksum of every file it hands on, each named by its path in the build: the images, the package indexes and the packages among them. The image and the package repository MUST be handed to the downstream release process as one unit.

#### Scenario: Complete manifest
- **WHEN** a build finishes successfully
- **THEN** the artifacts include this manifest, it names the board that was built and its device, it lists every other file of the artifacts with its checksum, and the vermagic it records matches the image kernel and the kmods in the repository

### Requirement: A changed working tree marked in the manifest
A build's manifest SHALL mark the commit it records as changed when the working tree differed from that commit in any file, an untracked file that is not ignored included.

#### Scenario: A file not committed
- **WHEN** a build runs in a working tree that holds a file that is neither committed nor ignored, and no other change
- **THEN** its manifest marks the commit it names as changed

### Requirement: Build stages need no secrets
Build stages in the public repository MUST NOT depend on any repository secret, and MUST NOT have permission to read signing keys.

#### Scenario: CI runs in a fork
- **WHEN** CI runs in a fork that has no secrets configured
- **THEN** both build stages complete successfully and produce unsigned build artifacts

### Requirement: Main's caches kept while branches run
The default branch's caches SHALL stay in the repository while other branches run. A run on another branch SHALL save a compiler cache or a download cache only when the repository's caches, with it and with what the run's other jobs may save at the same time, stay within the cache quota; otherwise it SHALL go on without saving it. It SHALL always save the toolchain its firmware jobs build on. A download cache SHALL be saved only by a job whose downloads all finished.

#### Scenario: A branch runs while main's caches fill the quota
- **WHEN** a branch's run would need more room than the quota leaves next to the default branch's caches
- **THEN** after the run every cache of the default branch is still there, the branch saved its toolchain and only the caches that fit, and its firmware jobs passed on the caches they restored

#### Scenario: A job that fails before its downloads end
- **WHEN** a firmware job fails before every source of its build is downloaded
- **THEN** it saves no download cache

#### Scenario: Room for the jobs that save at once
- **WHEN** the room left in the quota fits one board's compiler cache but not one for every board
- **THEN** no board's job of a branch's run saves its compiler cache

### Requirement: Caches of ended branches deleted
A run on the default branch SHALL delete the caches of every branch that is merged into it or no longer exists, and of every pull request that is closed.

#### Scenario: A merged branch
- **WHEN** a branch with caches of its own is merged into the default branch, and the default branch's next run ends
- **THEN** the repository holds no cache of that branch

#### Scenario: A closed pull request
- **WHEN** a pull request with caches of its own is closed, and the default branch's next run ends
- **THEN** the repository holds no cache of that pull request

### Requirement: System tests within job time limits
CI SHALL run every system test of a board exactly once per run, and the proxy's tests, those of the transparent proxy, its DNS, its engine and its state on the data disk, once more against the backend the others do not run against, split into jobs that each finish within their time limit on a usual runner with room for one at least 1.8 times slower.

#### Scenario: Every test in one job
- **WHEN** the paths of a board's system test jobs are taken together
- **THEN** each test module of the suite is selected by exactly one of them against honk, and by none twice against the same backend

#### Scenario: The proxy's tests against each backend
- **WHEN** the paths of the system test jobs that run against sing-box are taken together
- **THEN** they select the proxy's test modules alone, and the job hands each suite's backend to its tests

### Requirement: Workflows cancel only their own superseded runs
A run of a workflow SHALL cancel only the runs of the same workflow on the same ref that a newer commit superseded. A re-run of an older run MUST NOT cancel a newer one, and the weekly audit and a run for a push MUST NOT cancel each other.

#### Scenario: Re-run of an older run
- **WHEN** a job of an older run of the build workflow is re-run while a newer run of the same ref is in progress
- **THEN** the newer run goes on, and the re-run waits for it

#### Scenario: Weekly audit and a push
- **WHEN** a push to the default branch comes while the weekly audit runs
- **THEN** both runs go on

### Requirement: Documents that tests read run the tests
A change to a document that a system test reads SHALL run the build workflow, whose system tests read it; other changes to documentation alone SHALL NOT.

#### Scenario: A document a test reads
- **WHEN** a commit changes only a document that a system test reads
- **THEN** the build workflow runs for it

#### Scenario: A document no test reads
- **WHEN** a commit changes only documentation that no system test reads
- **THEN** the build workflow does not run for it

### Requirement: One pinned Nix in every job
Every job of the workflows SHALL install Nix through one definition, which pins the installing action to a commit that names the release of Nix and its installer's checksum, so that what runs with the release keys, and every build, gets a known Nix from an installer checked before it runs.

#### Scenario: Installer of every job
- **WHEN** the workflows' jobs are inspected
- **THEN** each installs Nix through the one definition, which names the installing action by a commit and sets no installer of its own

### Requirement: Every action pinned to a commit
Every action that the workflows and the repository's own actions use SHALL be named by a full commit SHA, with its release as a comment, so that no tag that someone else moves changes what runs. Dependabot SHALL propose their updates weekly, for the workflows and every local action, each release at least seven days old.

#### Scenario: Actions the workflows use
- **WHEN** the workflows, the repository's own actions and Dependabot's configuration are inspected
- **THEN** every action from outside the repository is named by a 40-character commit SHA with its release as a comment, and Dependabot watches the workflows and every local action with a cooldown of at least seven days

### Requirement: The locks proposed weekly
Dependabot SHALL propose, once a week and each in one pull request, newer inputs of the flake (`flake.lock`) and newer packages of the tests (`tests/uv.lock`), as for the actions, each at least seven days old. `upstream.lock` SHALL move by the weekly bump alone (release/upstream-bump).

#### Scenario: Dependabot's updates of the locks
- **WHEN** Dependabot's configuration is inspected
- **THEN** it watches the flake at the repository's root and the tests' project in `tests/`, weekly, every dependency of each in one group, with a cooldown of at least seven days

### Requirement: No credential left in a checkout
Every checkout of the workflows SHALL leave no credential in the repository's git configuration, so that no later step, build script or test reads a token from it. A step that pushes SHALL be the only step given its token.

#### Scenario: Checkouts of the workflows
- **WHEN** the workflows' checkout steps are inspected
- **THEN** each sets `persist-credentials` to false and passes no token

### Requirement: The workflows run recipes
Every step of the workflows SHALL run a `just` recipe or a pinned action, but for the runner's preparation, which comes before Nix, and the sign job, which runs the pinned signing tools alone (release/signing); what a step decides (which boards may be signed, whether the drill check passes, the pull request a bump opens) SHALL live in a script that the tests can run outside CI. What runs the build workflow, and each cache key, SHALL be written once, where the workflow and the scripts read it.

#### Scenario: The drill check's decision
- **WHEN** the tests run the drill check's script with each combination of the system tests', the signing's and the drills' results, for a push and for a pull request
- **THEN** it passes exactly when the system tests passed and every drill passed, or, on a push alone, when signing and with it every drill did not run

### Requirement: The build workflow's variables named for the project
The build workflow SHALL name every variable it gives all its steps, the run's profile among them, for the project (`ORBYT_`), so that no build tool those steps run takes one for a variable of its own.

#### Scenario: The run's profile in a variable of its own
- **WHEN** the workflow gives its steps the run's profile
- **THEN** the variable is named for the project, and OpenWrt's build, which takes `PROFILE` from the environment, builds the boards' devices

### Requirement: The emulator built once per run
The tests' emulator, which no public binary cache holds, SHALL be built at most once per run, in its host stage, and not at all when the repository's cache already holds the build of the same inputs. Every job that tests in the emulator SHALL take that build instead of building it again.

#### Scenario: A run's test jobs
- **WHEN** a run's system-test and drill jobs start
- **THEN** each gets the emulator the host stage built or restored, and none compiles it

### Requirement: The work volume only where a job makes it
A job of the workflows SHALL name the work volume (`ORBYT_WORKDIR`, `ORBYT_TESTDIR`) only when it prepares its runner, which makes the volume. A job that does not, such as signing and publishing, SHALL keep its scripts' scratch files in the runner's temporary directory.

#### Scenario: A job that does not prepare its runner
- **WHEN** the workflows' jobs are inspected
- **THEN** a job names the work volume exactly when it prepares its runner, and no workflow names it for all its jobs
