# release/signing Specification

## Purpose
Isolate release signing keys from untrusted third-party build steps, require explicit maintainer approval for every signature, bind signed artifacts to a verified release channel and monotonic sequence, and restrict device trust anchors strictly to project release public keys.

## Requirements

### Requirement: Build and signing are isolated
Cryptographic signing SHALL execute in a dedicated CI job running exclusively pinned, first-party-built signing binaries without invoking package build scripts or third-party build dependencies, while build jobs MUST hold zero access to signing secrets. Signing and publishing jobs SHALL always check out tooling from `main` regardless of which branch was built so feature or bump branches cannot alter signing logic.

#### Scenario: Check build job permissions
- **WHEN** build-stage job definitions and runtime environments are inspected
- **THEN** zero signing secrets are referenced or accessible at runtime

#### Scenario: Check what the signing job runs
- **WHEN** the signing job execution log is audited
- **THEN** only the pinned signing binaries ran to verify and sign downloaded artifacts, with zero package compilation

#### Scenario: A bump branch's signing code
- **WHEN** signing and publishing jobs run for a non-`main` branch build
- **THEN** both check out scripts and workflows from `main`, consuming only the built artifacts and `upstream.lock` from the target commit

### Requirement: Every signing requires manual approval
Every signing job execution SHALL be gated behind an explicit GitHub Environment approval by a repository maintainer; without approval, zero signed artifacts MUST be produced.

#### Scenario: No approval
- **WHEN** firmware builds finish and no maintainer approves the signing deployment gate
- **THEN** the signing job remains blocked waiting for approval and emits no signed artifacts

### Requirement: Indexes and images signed once verified
For each board, the signing job SHALL first verify that every file listed in the build manifest matches its SHA-256 digest and that the single-slot upgrade image carries valid target-device metadata. Only then SHALL it sign `apk` package indexes with the release `apk` key, sign the upgrade image with the release `usign` firmware key, and sign the updated manifest (which authenticates the raw factory image).

#### Scenario: Artifact does not match the manifest
- **WHEN** any downloaded build artifact's SHA-256 digest differs from the unsigned build manifest
- **THEN** signing aborts immediately and produces zero signed outputs

#### Scenario: Signed package index
- **WHEN** a router trusting solely the project's release public keys verifies a signed `apk` package index
- **THEN** signature verification succeeds

#### Scenario: An upgrade image without metadata
- **WHEN** an upgrade image listed in a build manifest lacks embedded device metadata
- **THEN** signing aborts naming the invalid image and emits zero signed outputs

#### Scenario: The factory image
- **WHEN** a board build completes signing
- **THEN** the raw factory image passes through bit-for-bit unchanged and its SHA-256 digest is covered by the signed manifest

### Requirement: Only its board's listed files signed
The signing job SHALL bind each downloaded artifact bundle to the board named by its artifact identifier—aborting on unknown boards, mismatched manifest board names, malformed checksum entries, or path-traversal/non-relative paths—and SHALL emit strictly the files listed in that verified manifest.

#### Scenario: A build of another board
- **WHEN** an artifact bundle uses an unknown board identifier or embeds a manifest naming a different board
- **THEN** signing aborts and produces no signed artifacts

#### Scenario: Manifest that names a path outside the build
- **WHEN** a build manifest lists a path escaping the build directory (such as `../...`)
- **THEN** signing aborts without writing outside its output directory and emits no signed artifacts

#### Scenario: A file the manifest does not list
- **WHEN** an input artifact bundle includes an extra unlisted file alongside manifest-listed files
- **THEN** the extra file is excluded from the signed output bundle

### Requirement: Signed by the tools the tree packages
Host signing binaries (`usign`, `ucert`, `fwtool`, and `apk`) pinned for the signing job SHALL match the exact upstream source revisions, tarballs, and patches packaged in the pinned OpenWrt tree so `apk` indexes and firmware trailers are signed by the exact format revision shipped on devices.

#### Scenario: The tools' pins against the tree
- **WHEN** the pinned OpenWrt tree updates `usign`, `ucert`, `fwtool`, or `apk` sources or patches without updating the host signing pins
- **THEN** static consistency checks fail and identify the mismatched signing tool

### Requirement: Each build signed as a release
Every signed board manifest SHALL record its release identity under signature: channel (`stable` on `main`; `candidate` on other branches) and monotonic sequence number (the build workflow's integer `run_number >= 1`). The signing tool MUST refuse invocations lacking a valid channel and positive integer sequence.

#### Scenario: Signed manifest
- **WHEN** a board build is signed for a specified release channel and sequence number
- **THEN** the signed manifest embeds that exact channel and sequence inside the signed payload

#### Scenario: No release named
- **WHEN** signing is invoked with a missing or invalid channel or a non-positive/non-integer sequence
- **THEN** signing aborts without producing signatures and reports the invalid parameter

### Requirement: Devices trust only release keys
Shipped firmware images SHALL install exclusively this project's release public keys under `/etc/apk/keys` and the firmware-signing `usign` public-key directory, and MUST NOT include ephemeral per-build keys or upstream OpenWrt release public keys.

#### Scenario: Check trust anchors in the image
- **WHEN** `/etc/apk/keys` and the `usign` firmware verification keyring inside a built rootfs image are listed
- **THEN** only this project's release public keys are present

#### Scenario: Index signed with another key
- **WHEN** `apk` on the router reads a package index signed by an untrusted key
- **THEN** `apk` rejects the untrusted package index

### Requirement: Key rotation support
On-device `apk` and `usign` trust directories SHALL support installing multiple release public keys simultaneously so overlapping old and new keys both verify cleanly across key-rotation windows.

#### Scenario: Rotation transition period
- **WHEN** a firmware image ships with both outgoing and incoming release public keys installed
- **THEN** artifacts and package indexes signed by either key pass verification

### Requirement: Release keys made on the maintainer's workstation
Release key generation SHALL run locally on a maintainer's Linux or macOS workstation using solely the repository's pinned quality tools, writing private keys exclusively into a newly created local directory (and uploading them to GitHub's signing environment secrets only when explicitly requested) while installing matching public keys into the repository keyring.

#### Scenario: Keys made for a release
- **WHEN** a maintainer generates a release keypair and signs a build with the resulting private keys
- **THEN** signing succeeds and every generated signature verifies against the public keys written into the repository keyring
