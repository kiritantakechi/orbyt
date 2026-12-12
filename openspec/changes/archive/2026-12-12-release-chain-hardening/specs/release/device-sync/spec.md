# Spec Delta

## MODIFIED Requirements

### Requirement: Candidates require opt-in
The device SHALL sync only stable releases by default. It SHALL sync prerelease candidates only after an administrator explicitly enables the candidate channel. Which channel a release is of SHALL be read from its signed manifest, not from how it is published.

#### Scenario: Default channel
- **WHEN** a newer candidate and an older stable release both exist and the device syncs with the default settings
- **THEN** only the stable release is synced

#### Scenario: Candidate published as a stable release
- **WHEN** a release signed as a candidate is published as the latest stable release
- **THEN** a device on the default channel refuses it and keeps its current release, and one on the candidate channel takes it

## ADDED Requirements

### Requirement: No release older than the current one
The device SHALL take a release only when its signed manifest names a sequence no lower than the current release's, so that no one able to change the published Releases can roll it back to an older signed release. A manifest that names no release MUST be refused. A release kept on the data disk SHALL be checked alike before it is current again.

#### Scenario: Older release published
- **WHEN** the latest release is signed with a lower sequence than the device's current release
- **THEN** the device refuses it, naming both sequences, and keeps its current release

#### Scenario: Manifest that names no release
- **WHEN** the latest release's manifest is signed without a channel and a sequence
- **THEN** the device refuses it and keeps its current release

#### Scenario: Older release kept on the disk
- **WHEN** a release kept on the data disk, older than the current one, is published as the latest again
- **THEN** the device refuses it without downloading anything, and keeps its current release
