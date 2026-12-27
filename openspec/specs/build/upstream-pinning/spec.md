# build/upstream-pinning Specification

## Purpose
Ensure that upstream sources, feeds, and patches used by every build are determined strictly by repository contents, apply reproducibly regardless of host git settings, and fail immediately before configuration if any patch conflicts.

## Requirements

### Requirement: Upstream sources pinned to commits
The upstream repositories (`openwrt`, `packages`, and `luci`) SHALL be fetched strictly by the repository URL and 40-character commit SHA recorded in `upstream.lock`. Builds MUST NOT track a branch `HEAD` or a mutable tag target.

#### Scenario: Same lock yields same sources
- **WHEN** sources are fetched at different times on different machines from the same `upstream.lock`
- **THEN** the commit SHAs checked out for every repository the lock pins match the lock

#### Scenario: Feeds configuration pinned to commits
- **WHEN** the feeds configuration is generated
- **THEN** every feed entry carries the commit SHA from the lock and references no branch name

### Requirement: Ordered patches, stop on failure
All modifications to upstream SHALL be stored as patch files in one directory per upstream repository, numbered contiguously from `0001` with no gaps and applied in file-name order. If any patch fails to apply cleanly, the build MUST abort and report that patch's file name. The resulting commit SHALL depend solely on `upstream.lock` and the patch files, independent of user or system git configuration.

#### Scenario: Patch conflict
- **WHEN** after an upstream update, a patch no longer applies cleanly
- **THEN** the build aborts and names the conflicting patch file, without generating configuration or producing anything

#### Scenario: All patches apply
- **WHEN** all patches apply cleanly
- **THEN** the resulting source tree depends only on `upstream.lock` and the patch files themselves, not on when the patches were applied

#### Scenario: A git configuration of the user's own
- **WHEN** the patches are applied by a user whose git configuration fixes whitespace on apply and signs every commit
- **THEN** the patched commit is the one a user without that configuration gets

#### Scenario: Contiguous patch numbering
- **WHEN** the patch series of each upstream repository is listed
- **THEN** its files are numbered contiguously from `0001` with no gaps

### Requirement: No remote scripts or in-place upstream edits
The build MUST NOT download remote scripts or patches to execute or apply, and MUST NOT mutate upstream files with in-place text substitution (such as `sed -i`). Upstream package source archives SHALL be retrieved only through hash-verified downloads.

#### Scenario: Audit build scripts
- **WHEN** all build scripts and CI workflows in the repository are inspected
- **THEN** no command is found that downloads and executes or applies remote scripts or patches, and no in-place text substitution on the upstream source tree is found

### Requirement: Reproducible build timestamp
The build's `SOURCE_DATE_EPOCH` SHALL equal the commit timestamp recorded for `openwrt` in `upstream.lock`, independent of when patches are applied or when the build runs.

#### Scenario: Same lock built at different times
- **WHEN** the same `upstream.lock` and the same patch set are built once each on different dates
- **THEN** both builds use the same `SOURCE_DATE_EPOCH`, and the build date recorded in the image is also the same

### Requirement: An upstream status in every patch
Every patch file in the repository SHALL declare an `Upstream-Status` trailer using OpenEmbedded's vocabulary:
- `Pending`: intended for upstream submission, not yet submitted;
- `Submitted [<where>]`: submitted upstream and awaiting review;
- `Backport [<source>]`: cherry-picked from upstream or another primary source;
- `Inappropriate [<reason>]`: specific to this project.

This applies across series patches, feed package patches, emulator patches, and staged upstream patches.

#### Scenario: Patch without a status
- **WHEN** a patch file has no `Upstream-Status` trailer, or one outside the vocabulary
- **THEN** the check fails, and names the patch

### Requirement: A write-up for every patch meant for upstream
Every `Pending` or `Submitted` patch SHALL have a corresponding write-up in `docs/patches.md`, and every write-up in `docs/patches.md` SHALL reference an existing `Pending` or `Submitted` patch file.

#### Scenario: Patch meant for upstream without a write-up
- **WHEN** a `Pending` or `Submitted` patch has no write-up in the patch documentation
- **THEN** the check fails, and names the patch

#### Scenario: Write-up without a patch
- **WHEN** the patch documentation has a write-up for a patch that no file in the repository holds
- **THEN** the check fails, and names the write-up

### Requirement: One fault per patch, each written up alike
Each upstream-bound patch SHALL address a single fault or feature without overlapping edits across patches so each can be submitted, refreshed, or dropped independently. Every `Pending` or `Submitted` patch write-up in `docs/patches.md` SHALL contain four sections in fixed order: `Problem`, `Why it matters here`, `What the patch does` (or `What the patches do`), and `Verification log`.

#### Scenario: A write-up without a section
- **WHEN** a patch's write-up lacks one of the sections, or has them in another order
- **THEN** the checks fail and name the patch and the section

### Requirement: Patches in their upstream's form
Non-`Backport` patches in `patches/{openwrt,packages,luci}/` SHALL obey OpenWrt commit-message limits: subject lines of at most 60 characters and body lines (excluding trailers) of at most 75 characters. Any inner package patch added by a series patch SHALL use OpenWrt `quilt refresh` format with `From`, `Date`, and `Subject` headers and no `diff --git` or `index` lines.

#### Scenario: A subject past OpenWrt's limit
- **WHEN** a patch of those series, not a backport, has a subject longer than 60 characters or a message line other than a trailer longer than 75
- **THEN** the checks fail and name the patch

#### Scenario: A package patch not in refresh form
- **WHEN** a package patch that a series patch adds lacks its From, Date or Subject header, or carries a `diff --git` or `index` line
- **THEN** the checks fail and name the series patch and the package patch
