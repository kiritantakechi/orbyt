# Spec Delta

## ADDED Requirements

### Requirement: Provenance of every Release
Before creating a GitHub Release, the publishing flow SHALL attest the build provenance of every asset listed in `SHA256SUMS` using GitHub artifact attestations so anyone can verify that this repository's workflow built and published the asset. A Release SHALL contain strictly the attested assets: if any asset differs from `SHA256SUMS` or `release.json` lists an asset absent from `SHA256SUMS`, publishing MUST fail without creating a Release.

#### Scenario: Attested before it is published
- **WHEN** the publish job runs
- **THEN** it assembles the release, attests the build provenance of every asset its checksum file lists, and only then creates the Release

#### Scenario: An asset changed after it was attested
- **WHEN** an asset of the assembled release no longer matches the checksum file
- **THEN** publishing fails and no Release is created

#### Scenario: An asset the checksum file does not list
- **WHEN** the assembled release names an asset the checksum file does not list
- **THEN** publishing fails and no Release is created

## MODIFIED Requirements

### Requirement: Main and the release tags do not move
The `main` branch SHALL be neither deleted nor force-pushed, and `r*` release tags SHALL be neither moved nor deleted, even by repository administrators. Published Releases SHALL be immutable so their assets and tags cannot change after publication. The weekly audit SHALL verify the branch and tag rulesets, and SHALL verify release immutability whenever its token has permission to read that setting.

#### Scenario: The repository's rules
- **WHEN** the weekly audit reads the repository's rules
- **THEN** main's rules forbid its deletion and every push that is not a fast-forward, an active tag ruleset forbids moving or deleting the `r*` tags, and releases are immutable
