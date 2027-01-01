# Spec Delta

## MODIFIED Requirements

### Requirement: Nothing downloaded beside the manifest's files
`orbyt-sync` SHALL download a release's manifest and signature first, and the files that the manifest lists only once its signature, board, channel, and sequence are accepted. Of the package archive it SHALL unpack those files alone, so that no other manifest, upgrade image, or link reaches the repository. It MUST reject any upstream release tag that is not a safe single-component filename.

#### Scenario: Package archive that carries more than packages
- **WHEN** a release's package tarball unexpectedly embeds a manifest file, an upgrade image, or a symbolic link
- **THEN** the release becomes current with the upgrade image and the packages that its signed manifest lists, and nothing else of the tarball

#### Scenario: Release name that is no file name
- **WHEN** the upstream release endpoint returns a release identifier such as `..` or one containing `/` or quotes
- **THEN** `orbyt-sync` rejects it before writing to disk and leaves the previous release active

### Requirement: No release older than the current one
To prevent downgrade attacks, `orbyt-sync` SHALL accept a target release—including releases already cached on the data disk—only when its signed manifest carries a monotonic release sequence number greater than or equal to the currently active local release's sequence. Manifests lacking signed channel and sequence fields MUST be rejected.

#### Scenario: Older release published
- **WHEN** the latest upstream release carries a signed sequence number lower than the device's active local release
- **THEN** `orbyt-sync` rejects the downgrade naming both sequence numbers, downloads nothing but the manifest and its signature, and retains the active release

#### Scenario: Manifest that names no release
- **WHEN** the latest upstream release carries a signed manifest missing channel or sequence metadata
- **THEN** `orbyt-sync` rejects it and retains the active release

#### Scenario: Older release kept on the disk
- **WHEN** a previously synced older release still cached on `/mnt/data/repo` is re-advertised upstream as latest
- **THEN** `orbyt-sync` rejects the downgrade immediately without re-downloading files and retains the active release
