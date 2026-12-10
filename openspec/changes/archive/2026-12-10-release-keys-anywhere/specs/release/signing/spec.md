# Spec Delta

## ADDED Requirements

### Requirement: Release keys made on the maintainer's workstation
The release keys SHALL be made on the maintainer's own workstation, Linux or macOS, with the repository's quality tools alone, and their private halves SHALL go nowhere but a new directory of the maintainer's choosing and, when asked, the signing environment's secrets. The keys SHALL be ones the release's signing tools sign with and verify against the public halves put into the keyring.

#### Scenario: Keys made for a release
- **WHEN** the maintainer makes a pair of release keys and a build is signed with them
- **THEN** the build is signed, and every signature verifies with the keyring the public halves went into
