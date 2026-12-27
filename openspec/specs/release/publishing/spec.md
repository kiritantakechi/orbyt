# release/publishing Specification

## Purpose
Defines what each release contains, where it is stored, and how it is organized; distinguishes candidates from stable releases; and ensures that all artifacts in one release come from the same build.

## Requirements

### Requirement: Publish after signing and drill
After each signing completes and every board passes the upgrade drill, a Release SHALL be created on GitHub. When the drill fails on any board, a Release MUST NOT be created. For each board, the Release SHALL contain that board's:
- factory image;
- signed single-slot upgrade image;
- repository archive, containing all packages and kmods from the same build;
- signed build manifest.

Each of these is named after the board's OpenWrt device. One checksum file SHALL cover every asset.

#### Scenario: Inspect Release contents
- **WHEN** a published Release is inspected
- **THEN**:
  - for each board, it contains the factory image, the upgrade image, the repository archive and the build manifest, named after the board's OpenWrt device;
  - it contains the checksum file;
  - the vermagic in each board's manifest matches the kernel version identifier that the kmods in that board's repository depend on

#### Scenario: Upgrade drill fails
- **WHEN** the signed artifacts of any board do not pass the upgrade drill
- **THEN** no Release is created

#### Scenario: A board missing
- **WHEN** the publishing flow lacks the signed build of a board
- **THEN** publishing fails and no Release is created

### Requirement: Candidates from bump PRs, stable releases from main
Builds from bump PRs SHALL be published as prereleases (candidates); builds made after merging into the main branch SHALL be published as stable releases. Which of the two a Release is SHALL follow the channel its builds were signed as, and its tag SHALL end with their sequence.

#### Scenario: PR build
- **WHEN** the build of a bump PR finishes signing
- **THEN** it appears as a prerelease and does not become the latest stable release

#### Scenario: Post-merge build
- **WHEN** the main-branch build after the PR is merged finishes signing
- **THEN** it is published as a stable release and becomes the latest stable release

### Requirement: A Release as its builds were signed
Publishing SHALL take a Release's channel and sequence from its builds' signed manifests. It MUST fail, creating no Release, when the boards' builds were signed as different releases, when they name no release, or when the branch that publishes does not publish their channel: stable releases from main alone, candidates from every other branch.

#### Scenario: A release signed for another branch
- **WHEN** builds signed as a candidate are published from main, or builds signed as stable from a bump branch
- **THEN** publishing fails, naming the branch and the channel, and no Release is created

#### Scenario: Boards signed as different releases
- **WHEN** the boards' builds name different channels or sequences
- **THEN** publishing fails and no Release is created

#### Scenario: Builds signed as no release
- **WHEN** the builds' manifests name no release
- **THEN** publishing fails and no Release is created

### Requirement: A Release from a current commit alone
A Release SHALL be published only from a commit that is current for its branch when publishing starts: the commit the branch holds, or one the branch has moved past by commits that change only files the build workflow does not run for, such as documentation. Its tag SHALL point at the commit that was built. A run of a commit its branch has moved past by a change to a file the build workflow runs for, a re-run among them, MUST NOT publish.

#### Scenario: A run its branch has moved past
- **WHEN** a run's publishing starts after its branch has moved to a newer commit that changes a file the build workflow runs for
- **THEN** publishing fails, naming both commits, and no Release is created

#### Scenario: A branch moved by documentation only
- **WHEN** a run's publishing starts after its branch has moved to newer commits that change only files the build workflow does not run for
- **THEN** the Release is published, and its tag points at the commit that was built

#### Scenario: Tag of a Release
- **WHEN** a Release is published
- **THEN** its tag points at the commit that was built

### Requirement: One Release of a run
A run of the build workflow SHALL publish at most one Release, however often its publishing runs. The Release's tag SHALL come from the builds alone: the day of the commit they were built from, OpenWrt's commit and their sequence. Publishing SHALL remove a draft of that tag, which a try cut short left, before it creates the Release, and SHALL leave a Release that is published as it is.

#### Scenario: A publish cut short
- **WHEN** publishing runs again after a try that left a draft of the Release
- **THEN** the draft is gone and the Release is published

#### Scenario: Published already
- **WHEN** publishing runs again after a try that published the Release
- **THEN** it succeeds, and the repository holds that one Release

#### Scenario: The tag of the builds
- **WHEN** the same signed builds are assembled on two different days
- **THEN** both releases bear the same tag, whose date is that of the commit built

### Requirement: Artifacts come from one build
Each board's images and repository archive SHALL come from one build of that board: if their run identifiers in the build manifest do not match, publishing MUST fail. The builds of all boards in a Release SHALL come from the same sources: if their manifests differ in the `upstream.lock` hash, the patch queue hash, the upstream commit or the commit of this repository they were built from, publishing MUST fail.

#### Scenario: Artifacts mixed from two builds
- **WHEN** the publishing flow receives images and a repository archive from two different builds
- **THEN** publishing fails and no Release is created

#### Scenario: Boards built from different sources
- **WHEN** the publishing flow receives the builds of two boards made from different sources
- **THEN** publishing fails and no Release is created

#### Scenario: Boards built from different commits of this repository
- **WHEN** the publishing flow receives the builds of two boards made from the same upstream sources but different commits of this repository
- **THEN** publishing fails and no Release is created

### Requirement: Traceable release notes
The Release notes SHALL list the SHA of every repository in the `upstream.lock` used for this build, in the lock's order, and the patch queue hash. Publishing SHALL read the lock of the commit built, not of the code that publishes, and MUST fail when that lock is not the one the builds were made from.

#### Scenario: View release notes
- **WHEN** the notes of a Release are opened
- **THEN** the SHA of every repository `upstream.lock` pins (openwrt, packages and luci) and the patch queue hash are visible

#### Scenario: A lock that is not the builds'
- **WHEN** publishing runs with an `upstream.lock` other than the one in the builds' manifests
- **THEN** publishing fails and no Release is created

#### Scenario: The lock of the commit built
- **WHEN** main's code publishes the build of a branch whose `upstream.lock` moved
- **THEN** the notes list the SHAs of the branch's lock

### Requirement: Main and the release tags do not move
main SHALL be neither deleted nor rewritten, and a Release's tag SHALL be neither moved nor deleted, by anyone, the maintainer's tokens included. The weekly audit SHALL read these rules back.

#### Scenario: The repository's rules
- **WHEN** the weekly audit reads the repository's rules
- **THEN** main's rules forbid its deletion and every push that is not a fast-forward, and an active tag ruleset forbids moving or deleting the `r*` tags
