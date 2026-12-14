# Spec Delta

## ADDED Requirements

### Requirement: Published crates carried with a fix
A published crate the Rust workspace needs with a fix that no release has yet SHALL be carried as `crates/vendor/<name>`, its published source with the patch `crates/vendor/<name>.patch` applied and nothing else changed, and put in the build by `crates/Cargo.toml`'s `[patch.crates-io]`. The lockfile SHALL build every carried crate from its copy, so that a dependency that moves past the carried version is noticed.

#### Scenario: A carried crate left out of the build
- **WHEN** the lockfile no longer takes a carried crate from its copy, or keeps its `[patch]` entry as unused
- **THEN** the check fails and names the crate

#### Scenario: A carried crate without its fix
- **WHEN** a carried crate's copy does not hold its patch
- **THEN** the check fails and names the crate
