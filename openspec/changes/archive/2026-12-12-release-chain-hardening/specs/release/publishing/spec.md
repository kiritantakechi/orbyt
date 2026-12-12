# Spec Delta

## MODIFIED Requirements

### Requirement: Candidates from bump PRs, stable releases from main
Builds from bump PRs SHALL be published as prereleases (candidates); builds made after merging into the main branch SHALL be published as stable releases. Which of the two a Release is SHALL follow the channel its builds were signed as, and its tag SHALL end with their sequence.

#### Scenario: PR build
- **WHEN** the build of a bump PR finishes signing
- **THEN** it appears as a prerelease and does not become the latest stable release

#### Scenario: Post-merge build
- **WHEN** the main-branch build after the PR is merged finishes signing
- **THEN** it is published as a stable release and becomes the latest stable release

### Requirement: Traceable release notes
The Release notes SHALL list the SHA of every repository in the `upstream.lock` used for this build, in the lock's order, and the patch queue hash. Publishing SHALL read the lock of the commit built, not of the code that publishes, and MUST fail when that lock is not the one the builds were made from.

#### Scenario: View release notes
- **WHEN** the notes of a Release are opened
- **THEN** the SHA of every repository `upstream.lock` pins (openwrt, packages, luci and daeuniverse) and the patch queue hash are visible

#### Scenario: A lock that is not the builds'
- **WHEN** publishing runs with an `upstream.lock` other than the one in the builds' manifests
- **THEN** publishing fails and no Release is created

#### Scenario: The lock of the commit built
- **WHEN** main's code publishes the build of a branch whose `upstream.lock` moved
- **THEN** the notes list the SHAs of the branch's lock

## ADDED Requirements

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

### Requirement: Main and the release tags do not move
main SHALL be neither deleted nor rewritten, and a Release's tag SHALL be neither moved nor deleted, by anyone, the maintainer's tokens included. The weekly audit SHALL read these rules back.

#### Scenario: The repository's rules
- **WHEN** the weekly audit reads the repository's rules
- **THEN** main's rules forbid its deletion and every push that is not a fast-forward, and an active tag ruleset forbids moving or deleting the `r*` tags
