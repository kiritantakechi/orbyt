# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Each build signed as a release
Every board's manifest SHALL be signed with the release it belongs to: its channel, stable on main and candidate on any other branch, and its sequence, the build workflow's run number, which grows with every run. Signing MUST refuse to sign a build as no release.

#### Scenario: Signed manifest
- **WHEN** a build is signed as a release of a channel and a sequence
- **THEN** its signed manifest names that channel and that sequence, under the manifest's signature

#### Scenario: No release named
- **WHEN** signing is asked for no channel, a channel other than stable or candidate, or a sequence that is not a whole number from 1
- **THEN** it signs nothing and names what it was not given
