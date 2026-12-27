# Spec Delta

## MODIFIED Requirements

### Requirement: Staged build within job time limits
CI SHALL split the build into two stages. The host stage SHALL build, once for every board, the host tools and every toolchain the firmware needs: the cross toolchain, Rust's and Go's. The firmware stage SHALL build a board's target code on them, once per board, and MUST NOT compile any of them. Each job MUST finish within the 6-hour limit of GitHub-hosted runners, with 5 hours as an internal target to leave headroom.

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
- its build files and build scripts (`rules.mk`, `include/` and `scripts/`), which the host tools' and the toolchain's makefiles include and run, and which pin Rust;
- the Go directory of the packages feed.

#### Scenario: Only the packages feed updated
- **WHEN** the packages feed's SHA in `upstream.lock` changes, but not its Go directory
- **THEN** the host stage's cache still hits

#### Scenario: Toolchain inputs change
- **WHEN** the tools or toolchain directories of the openwrt repository, its generic kernel files, or the Go directory of the packages feed, change
- **THEN** the host stage's cache is invalidated and rebuilt

#### Scenario: A build file of OpenWrt changes
- **WHEN** a file of the openwrt repository's `include/` or `scripts/` changes, and nothing else of the key's inputs changes
- **THEN** the host stage's cache is invalidated and rebuilt
