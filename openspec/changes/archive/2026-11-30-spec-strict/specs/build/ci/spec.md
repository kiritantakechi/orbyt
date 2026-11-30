# Spec Delta

## REMOVED Requirements

### Requirement: Cache keyed on actual inputs
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Host stage cache keyed on the sources it builds", "Host stage cache keyed on its target and configuration", "A compiler cache for each stage" and "Caches deleted by a current run alone", below, hold its text and its scenarios between them.

### Requirement: Image and kmods from the same build
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Image and kmods under one manifest" and "A changed working tree marked in the manifest", below, hold its text and its scenarios between them.

### Requirement: Main's caches kept whole
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Main's caches kept while branches run" and "Caches of ended branches deleted", below, hold its text and its scenarios between them.

## ADDED Requirements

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
