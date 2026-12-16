# Spec Delta

## ADDED Requirements

### Requirement: Main's toolchains kept in the registry
Main's runs SHALL keep each toolchain archive they build or restore, which the registry does not hold yet, in the repository's package registry under its key, attested by the run. Only a job that builds nothing SHALL be able to write to the registry.

#### Scenario: Who publishes
- **WHEN** the workflows' jobs are inspected
- **THEN** one job alone may write to the registry; it runs on main's pushes, builds nothing, and publishes the archive the host stage handed it after attesting it, under its key, linked to the repository

### Requirement: A lost toolchain taken from the registry
A host stage whose cache lacks the toolchain of its key, and a firmware job whose cache lost it, SHALL take it from the registry when main's run of the build workflow attested it. The host stage SHALL build the toolchain only when the registry holds none so attested.

#### Scenario: The cache lost main's toolchain
- **WHEN** a run's cache holds no toolchain of its key, and main's run published and attested it
- **THEN** the host stage takes the registry's archive, builds no toolchain, and saves it for the run's firmware jobs

#### Scenario: An archive without main's attestation
- **WHEN** the registry holds an archive under the key that main's run of the build workflow did not attest
- **THEN** the host stage leaves it, says so on the run, and builds the toolchain

#### Scenario: A key the registry lacks
- **WHEN** neither the cache nor the registry holds the toolchain of the run's key
- **THEN** the host stage builds it
