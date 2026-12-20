# build/upstream-pinning Specification

## Purpose
Ensure that the upstream sources, feeds, and patches used by each build are determined entirely by repository contents and are reproducible, and that any broken patch surfaces immediately, before the build starts.

## Requirements

### Requirement: Upstream sources pinned to commits
The four upstream repositories, openwrt, packages, luci, and daeuniverse's OpenWrt feed (daeuniverse), SHALL be fetched by the URL and commit SHA recorded in `upstream.lock`. Builds MUST NOT use a branch HEAD or the current target of a tag.

#### Scenario: Same lock yields same sources
- **WHEN** sources are fetched at different times on different machines from the same `upstream.lock`
- **THEN** the commit SHAs checked out for all four repositories match the lock

#### Scenario: Feeds configuration pinned to commits
- **WHEN** the feeds configuration is generated
- **THEN** every feed entry carries the commit SHA from the lock and references no branch name

### Requirement: Ordered patches, stop on failure
All modifications to upstream SHALL be stored in the repository as patch files, in one directory per upstream repository, and applied in file name order. When any patch does not apply cleanly, the build MUST abort and report that patch's file name. The commit the patches make SHALL depend on nothing but `upstream.lock` and the patch files: neither the user's nor the system's git configuration changes it.

#### Scenario: Patch conflict
- **WHEN** after an upstream update, a patch no longer applies cleanly
- **THEN** the build aborts and names the conflicting patch file, without generating configuration or producing anything

#### Scenario: All patches apply
- **WHEN** all patches apply cleanly
- **THEN** the resulting source tree depends only on `upstream.lock` and the patch files themselves, not on when the patches were applied

#### Scenario: A git configuration of the user's own
- **WHEN** the patches are applied by a user whose git configuration fixes whitespace on apply and signs every commit
- **THEN** the patched commit is the one a user without that configuration gets

### Requirement: No remote scripts or in-place upstream edits
The build MUST NOT download scripts or patches from the network to execute or apply, and MUST NOT modify upstream files with in-place text substitution (for example `sed -i`). Upstream package source archives SHALL be fetched through hash-verified downloads.

#### Scenario: Audit build scripts
- **WHEN** all build scripts and CI workflows in the repository are inspected
- **THEN** no command is found that downloads and executes or applies remote scripts or patches, and no in-place text substitution on the upstream source tree is found

### Requirement: Reproducible build timestamp
The `SOURCE_DATE_EPOCH` used by the build SHALL equal the commit time of the openwrt commit in `upstream.lock`, regardless of when the patches were applied.

#### Scenario: Same lock built at different times
- **WHEN** the same `upstream.lock` and the same patch set are built once each on different dates
- **THEN** both builds use the same `SOURCE_DATE_EPOCH`, and the build date recorded in the image is also the same

### Requirement: An upstream status in every patch
Every patch file in the repository SHALL state its upstream status in an `Upstream-Status` trailer of its own, in OpenEmbedded's vocabulary:
- `Pending`: meant for upstream, not submitted;
- `Submitted [<where>]`: submitted, under review;
- `Backport [<source>]`: taken from upstream or another primary source;
- `Inappropriate [<reason>]`: project-specific.

This covers the series applied to the sources, the feed's own packages' patches, QEMU's, and those prepared for upstream but not carried.

#### Scenario: Patch without a status
- **WHEN** a patch file has no `Upstream-Status` trailer, or one outside the vocabulary
- **THEN** the check fails, and names the patch

### Requirement: A write-up for every patch meant for upstream
Every `Pending` or `Submitted` patch SHALL have a write-up in the patch documentation, and every write-up SHALL name a patch that exists.

#### Scenario: Patch meant for upstream without a write-up
- **WHEN** a `Pending` or `Submitted` patch has no write-up in the patch documentation
- **THEN** the check fails, and names the patch

#### Scenario: Write-up without a patch
- **WHEN** the patch documentation has a write-up for a patch that no file in the repository holds
- **THEN** the check fails, and names the write-up

### Requirement: One fault per patch, each written up alike
Each patch SHALL change one thing: a fix for one fault, or one feature. Two patches MUST NOT change the same lines in turn, so that each can be taken, refreshed or dropped on its own, as upstream would take it. Every patch that is not upstream's own SHALL have a write-up in docs/patches.md with the same sections, in the same order: the problem, why it matters here, what the patch does, and its verification log.

#### Scenario: A write-up without a section
- **WHEN** a patch's write-up lacks one of the sections, or has them in another order
- **THEN** the checks fail and name the patch and the section

### Requirement: Patches in their upstream's form
A patch of the openwrt, packages, luci or daeuniverse series SHALL keep OpenWrt's limits: a subject of 60 characters at most and message lines of 75, trailers aside; a backport keeps upstream's message. A package patch that a series patch adds SHALL be in the form `make package/<name>/refresh` writes, under a git-am header (From, Date, Subject), without git's `diff --git` and `index` lines.

#### Scenario: A subject past OpenWrt's limit
- **WHEN** a patch of those series, not a backport, has a subject longer than 60 characters or a message line other than a trailer longer than 75
- **THEN** the checks fail and name the patch

#### Scenario: A package patch not in refresh form
- **WHEN** a package patch that a series patch adds lacks its From, Date or Subject header, or carries a `diff --git` or `index` line
- **THEN** the checks fail and name the series patch and the package patch
