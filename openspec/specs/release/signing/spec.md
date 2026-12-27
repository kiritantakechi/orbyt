# release/signing Specification

## Purpose
Defines the isolation, approval, and targets of release signing, and requires devices to trust only the release public keys. This way, even if third-party code executed during the build is poisoned, it cannot obtain a key that can impersonate the publisher long term.

## Requirements

### Requirement: Build and signing are isolated
Signing SHALL happen in a separate job. That job runs only signing tools pinned by the repository and built from first-party sources, and MUST NOT execute any package build scripts or third-party dependencies. The build job MUST NOT have access to the signing keys. Signing and publishing SHALL run main's code, whichever branch's build they sign, so that no branch changes how its own build is signed.

#### Scenario: Check build job permissions
- **WHEN** the build job's definition and runtime environment are inspected
- **THEN** they reference no signing keys, and no signing key is readable at runtime

#### Scenario: Check what the signing job runs
- **WHEN** the signing job's execution log is inspected
- **THEN** only the pinned signing tools ran, verifying and signing the downloaded artifacts, and no package was compiled

#### Scenario: A bump branch's signing code
- **WHEN** the signing and publishing jobs of a run that is not main's are inspected
- **THEN** both check out main's code, and of the commit built only its artifacts and its `upstream.lock` reach them

### Requirement: Every signing requires manual approval
Each signing SHALL require explicit approval from a repository maintainer. Without approval, signed artifacts MUST NOT be produced.

#### Scenario: No approval
- **WHEN** the build completes and the maintainer does not approve signing
- **THEN** the signing job stays in the waiting state and produces no signed artifacts

### Requirement: Indexes and images signed once verified
For every board's build, the signing job SHALL sign all package indexes with the release apk key, and the upgrade image with the release firmware key. The signed manifest SHALL vouch for the factory image, in which no router reads a signature. Before signing, the job MUST verify that every file the build's manifest lists matches its checksum there, and that the upgrade image carries metadata, without which no router takes it.

#### Scenario: Artifact does not match the manifest
- **WHEN** the checksum of an artifact to be signed differs from the record in the build manifest
- **THEN** signing aborts and produces no signed artifacts

#### Scenario: Signed package index
- **WHEN** a device with only the release public key installed reads the signed package index
- **THEN** the index signature verifies

#### Scenario: An upgrade image without metadata
- **WHEN** the upgrade image a build's manifest lists carries no metadata
- **THEN** signing aborts, naming the image, and produces no signed artifacts

#### Scenario: The factory image
- **WHEN** a build is signed
- **THEN** its factory image is passed on unchanged, and the signed manifest lists its checksum

### Requirement: Only its board's listed files signed
The signing job SHALL take each build as the build of the board its artifact is named after, refuse a manifest that names another board, a malformed checksum line or a file that is no plain path inside the build, and pass on only the files the manifest lists.

#### Scenario: A build of another board
- **WHEN** a build's artifact is named after no board, or its manifest names another board than its artifact does
- **THEN** signing aborts and produces no signed artifacts

#### Scenario: Manifest that names a path outside the build
- **WHEN** a build's manifest names a file by a path that leads out of its directory
- **THEN** signing aborts, produces no signed artifacts, and writes nothing outside its output directory

#### Scenario: A file the manifest does not list
- **WHEN** a build holds a file its manifest does not list
- **THEN** the signed build does not hold it

### Requirement: Signed by the tools the tree packages
The pinned signing tools (usign, ucert, fwtool and apk) SHALL be of the revisions that the packages of them in the pinned OpenWrt build, and apk of the same source archive with the same patches, so that a package index is signed by the apk that wrote it.

#### Scenario: The tools' pins against the tree
- **WHEN** a build's tree packages another revision, archive or patch of a signing tool than the repository pins for the signing job
- **THEN** the build's checks fail and name the tool

### Requirement: Each build signed as a release
Every board's manifest SHALL be signed with the release it belongs to: its channel, stable on main and candidate on any other branch, and its sequence, the build workflow's run number, which grows with every run. Signing MUST refuse to sign a build as no release.

#### Scenario: Signed manifest
- **WHEN** a build is signed as a release of a channel and a sequence
- **THEN** its signed manifest names that channel and that sequence, under the manifest's signature

#### Scenario: No release named
- **WHEN** signing is asked for no channel, a channel other than stable or candidate, or a sequence that is not a whole number from 1
- **THEN** it signs nothing and names what it was not given

### Requirement: Devices trust only release keys
The firmware image SHALL contain only the release public keys as the trust anchor for packages and firmware. It MUST NOT contain keys generated temporarily during the build, and MUST NOT contain the official OpenWrt public keys.

#### Scenario: Check trust anchors in the image
- **WHEN** `/etc/apk/keys` and the firmware signing public key directory in the image are listed
- **THEN** they contain only this project's release public keys

#### Scenario: Index signed with another key
- **WHEN** the device reads a package index signed with another key
- **THEN** the package manager refuses to use the index

### Requirement: Key rotation support
The trust anchor SHALL support holding several release public keys at once, so that during a key rotation, artifacts signed by either the old or the new key are accepted throughout the transition period.

#### Scenario: Rotation transition period
- **WHEN** the image contains both the old and the new release public keys
- **THEN** package indexes signed with either key pass verification

### Requirement: Release keys made on the maintainer's workstation
The release keys SHALL be made on the maintainer's own workstation, Linux or macOS, with the repository's quality tools alone, and their private halves SHALL go nowhere but a new directory of the maintainer's choosing and, when asked, the signing environment's secrets. The keys SHALL be ones the release's signing tools sign with and verify against the public halves put into the keyring.

#### Scenario: Keys made for a release
- **WHEN** the maintainer makes a pair of release keys and a build is signed with them
- **THEN** the build is signed, and every signature verifies with the keyring the public halves went into
