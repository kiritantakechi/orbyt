# Spec Delta

## ADDED Requirements

### Requirement: Rust checked at its minimum version
The Rust workspace SHALL be formatted by rustfmt and SHALL pass clippy with the workspace's lints, every warning an error, both with the quality shell's Rust, which is the workspace's minimum supported version. Its tests SHALL run with the unit tests. A host the daemons do not build for SHALL report clippy skipped, never passed.

#### Scenario: A Rust warning
- **WHEN** a daemon's code gains a warning of the workspace's lints
- **THEN** the clippy check fails and names the file, the line and the lint

#### Scenario: Unformatted Rust
- **WHEN** a daemon's code is committed unformatted
- **THEN** the rustfmt check fails and names the file, and the formatter's rustfmt fixes it
