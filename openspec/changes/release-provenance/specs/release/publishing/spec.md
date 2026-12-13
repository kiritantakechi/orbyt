# Spec Delta

## ADDED Requirements

### Requirement: Provenance of every Release
Before a Release is created, the publishing flow SHALL attest the build provenance of every asset the checksum file lists, with GitHub's artifact attestations, so that anyone can verify that the asset was built and published by this repository's workflow. A Release SHALL carry exactly the assets attested: when an asset no longer matches the checksum file, or the Release would carry an asset the checksum file does not list, no Release is created.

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
main SHALL be neither deleted nor rewritten, and a Release's tag SHALL be neither moved nor deleted, by anyone, the maintainer's tokens included. A published Release's assets SHALL NOT change: releases are immutable. The weekly audit SHALL read these rules back, and the releases' immutability wherever its token may read it.

#### Scenario: The repository's rules
- **WHEN** the weekly audit reads the repository's rules
- **THEN** main's rules forbid its deletion and every push that is not a fast-forward, an active tag ruleset forbids moving or deleting the `r*` tags, and releases are immutable
