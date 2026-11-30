# Spec Delta

## REMOVED Requirements

### Requirement: Activate only when complete and verified
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "A release current only when complete and verified" and "Nothing downloaded beside the manifest's files", below, hold its text and its scenarios between them.

## ADDED Requirements

### Requirement: A release current only when complete and verified
A new release SHALL become the locally available version only after all of its files are downloaded and match the checksums in its signed build manifest, which MUST list the upgrade image and the package indexes. A partially downloaded release, or one whose files do not match its manifest, MUST NOT be visible to apk or the upgrade command. A release SHALL be on the disk in full before it becomes the current one.

#### Scenario: Sync interrupted midway
- **WHEN** a sync is interrupted halfway through
- **THEN** apk and the upgrade command still see the previous complete release

#### Scenario: File that does not match the manifest
- **WHEN** a release's upgrade image differs from the checksum its signed manifest lists, and the device syncs it
- **THEN** the sync fails, and apk and the upgrade command still see the previous complete release

#### Scenario: Power cut right after a sync
- **WHEN** the device loses power as soon as a sync has made a release current, and boots again
- **THEN** every file of the current release matches its manifest

### Requirement: Nothing downloaded beside the manifest's files
Nothing the sync downloads SHALL replace the verified manifest or add an upgrade image beside the one it names, and a release name the release service gives SHALL be refused unless it is a plain file name.

#### Scenario: Package archive that carries more than packages
- **WHEN** a release's package archive also carries a manifest, an upgrade image or a symbolic link, and the device syncs it
- **THEN** the sync fails, and apk and the upgrade command still see the previous complete release

#### Scenario: Release name that is no file name
- **WHEN** the release service names the newest release `..`, or a name holding a slash or a quote, and the device syncs
- **THEN** the sync fails before it writes anything, and apk and the upgrade command still see the previous complete release
