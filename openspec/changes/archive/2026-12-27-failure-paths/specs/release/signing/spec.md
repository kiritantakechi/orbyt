# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Signed by the tools the tree packages
The pinned signing tools (usign, ucert, fwtool and apk) SHALL be of the revisions that the packages of them in the pinned OpenWrt build, and apk of the same source archive with the same patches, so that a package index is signed by the apk that wrote it.

#### Scenario: The tools' pins against the tree
- **WHEN** a build's tree packages another revision, archive or patch of a signing tool than the repository pins for the signing job
- **THEN** the build's checks fail and name the tool
