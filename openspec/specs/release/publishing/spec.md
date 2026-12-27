# release/publishing Specification

## Purpose
Define GitHub Release contents, naming, channel separation (`candidate` prereleases versus `stable` releases), single-build provenance consistency across boards, traceable release notes, and branch/tag immutability rules.

## Requirements

### Requirement: Publish after signing and drill
A GitHub Release SHALL be published strictly after artifact signing completes and every supported board passes the emulator upgrade drill; if any board fails its drill or is missing, no Release MUST be created. For each board (named by OpenWrt device ID), the Release SHALL bundle its factory image, signed single-slot upgrade image, complete package/kmod repository archive, and signed build manifest, covered by one `SHA256SUMS` file.

#### Scenario: Inspect Release contents
- **WHEN** a published GitHub Release is inspected
- **THEN**:
  - every supported board has its factory image, signed upgrade image, package repository archive, and signed manifest named after its OpenWrt device ID;
  - a unified checksum file covers every release asset;
  - each board manifest's `vermagic` matches the kernel dependency hash of the `kmod-*` packages inside its repository archive

#### Scenario: Upgrade drill fails
- **WHEN** signed artifacts for any supported board fail the emulator upgrade drill
- **THEN** publishing aborts and no GitHub Release is created

#### Scenario: A board missing
- **WHEN** signed build artifacts for any supported board are absent during release assembly
- **THEN** publishing fails and no GitHub Release is created

### Requirement: Candidates from bump PRs, stable releases from main
Builds originating from upstream-bump pull request branches SHALL publish as GitHub prereleases (`candidate`), whereas post-merge builds on `main` SHALL publish as full `stable` Releases. Pre-release status SHALL derive directly from the signed manifest channel, and the GitHub Release tag SHALL end with the signed sequence number.

#### Scenario: PR build
- **WHEN** a bump-branch build completes signing and passes upgrade drills
- **THEN** it publishes as a GitHub prerelease without replacing the repository's latest stable Release

#### Scenario: Post-merge build
- **WHEN** a `main`-branch build after merging a bump PR completes signing and passes upgrade drills
- **THEN** it publishes as a stable GitHub Release and becomes the latest stable Release

### Requirement: A Release as its builds were signed
Release assembly SHALL read the release channel and sequence number directly from each board's signed manifest, and MUST abort without creating a Release if boards disagree on channel or sequence, omit release metadata, or mismatch the publishing branch's allowed channel (`stable` on `main` only; `candidate` on non-`main` branches).

#### Scenario: A release signed for another branch
- **WHEN** `candidate`-signed builds are passed to `main` publishing, or `stable`-signed builds are passed to a bump branch
- **THEN** publishing aborts naming the branch/channel mismatch and creates no Release

#### Scenario: Boards signed as different releases
- **WHEN** board manifests in one assembly differ in signed channel or sequence number
- **THEN** publishing aborts and creates no Release

#### Scenario: Builds signed as no release
- **WHEN** board manifests lack signed release channel and sequence fields
- **THEN** publishing aborts and creates no Release

### Requirement: A Release from a current commit alone
Publishing SHALL proceed solely when the built commit remains current for its branch at publish start—meaning either the branch `HEAD` equals the built commit or any newer commits on that branch touched exclusively non-build paths (such as documentation). The Release tag SHALL target the exact built commit SHA; runs superseded by newer build-triggering commits (including manual re-runs) MUST NOT publish.

#### Scenario: A run its branch has moved past
- **WHEN** publishing starts after the target branch advanced to a newer commit modifying build-watched paths
- **THEN** publishing aborts naming both commits and creates no Release

#### Scenario: A branch moved by documentation only
- **WHEN** publishing starts after the target branch advanced solely via commits touching non-build documentation files
- **THEN** the Release publishes normally and tags the exact built commit SHA

#### Scenario: Tag of a Release
- **WHEN** a GitHub Release is published
- **THEN** its git tag points directly to the built source commit

### Requirement: One Release of a run
Each build workflow run SHALL publish at most one GitHub Release regardless of publish-job retries. The Release tag SHALL derive deterministically from build metadata alone (built commit date, short OpenWrt SHA, and release sequence). Before publishing, retries SHALL delete any leftover draft Release carrying that tag while leaving an already published Release untouched and succeeding idempotently.

#### Scenario: A publish cut short
- **WHEN** a retried publish job runs after an interrupted attempt left behind a draft Release for that tag
- **THEN** the stale draft is deleted and the complete Release publishes cleanly

#### Scenario: Published already
- **WHEN** a retried publish job runs after the Release for that tag was already published
- **THEN** the retry exits zero without duplicating or mutating the published Release

#### Scenario: The tag of the builds
- **WHEN** identical signed build artifacts are assembled on two different calendar dates
- **THEN** both assemblies compute the exact same Release tag anchored to the built commit's date

### Requirement: Artifacts come from one build
Within each board, images and the package repository archive MUST share an identical build run ID in the manifest. Across all boards in a Release, manifests MUST agree on `upstream.lock` hash, patch-series hash, pinned upstream commit, and repository commit SHA; any discrepancy MUST abort publishing without creating a Release.

#### Scenario: Artifacts mixed from two builds
- **WHEN** release assembly receives images and a package archive produced by two different build runs
- **THEN** publishing fails and no Release is created

#### Scenario: Boards built from different sources
- **WHEN** release assembly receives two boards built against different upstream locks or patch sets
- **THEN** publishing fails and no Release is created

#### Scenario: Boards built from different commits of this repository
- **WHEN** release assembly receives two boards sharing upstream sources but built from different commits of this repository
- **THEN** publishing fails and no Release is created

### Requirement: Traceable release notes
Generated Release notes SHALL list the pinned 40-character commit SHA of every repository in `upstream.lock` (in lockfile order) alongside the patch-series hash. Publishing SHALL read the `upstream.lock` from the built commit rather than `main`'s publishing checkout, and MUST abort if that lockfile hash mismatches the build manifests.

#### Scenario: View release notes
- **WHEN** published GitHub Release notes are viewed
- **THEN** the exact commit SHAs for `openwrt`, `packages`, and `luci` plus the patch-series hash are listed

#### Scenario: A lock that is not the builds'
- **WHEN** release assembly is passed an `upstream.lock` whose digest differs from the build manifests
- **THEN** publishing fails and creates no Release

#### Scenario: The lock of the commit built
- **WHEN** `main`'s publishing job generates notes for a bump-branch build whose `upstream.lock` differs from `main`'s
- **THEN** the Release notes record the SHAs from the bump branch's `upstream.lock`

### Requirement: Main and the release tags do not move
The `main` branch SHALL forbid deletion and non-fast-forward force pushes, and `r*` Release tags SHALL forbid deletion or retargeting by any actor, including repository administrators. The scheduled weekly audit SHALL verify these active GitHub rulesets.

#### Scenario: The repository's rules
- **WHEN** the weekly audit queries GitHub repository rulesets
- **THEN** `main` blocks deletion and non-fast-forward pushes, and an active tag ruleset blocks moving or deleting `r*` tags
