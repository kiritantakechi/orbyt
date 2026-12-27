# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
