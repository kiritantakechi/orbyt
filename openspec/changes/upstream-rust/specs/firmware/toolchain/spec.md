# Spec Delta

## MODIFIED Requirements

### Requirement: Rust packages compiled as the C packages
Target Rust packages, and the standard library they link, SHALL be compiled at the optimization level of the target C packages, and for the board's CPU: the LITTLE core of its `-mcpu`, `cortex-a53` for the NanoPi R4S and `cortex-a55` for the NanoPi R6S, whose instructions the big core runs as well.

#### Scenario: Check a Rust package's flags
- **WHEN** the release profile and the compiler flags a target Rust package's build hands to cargo are inspected
- **THEN** its optimization level is that of the C packages' last `-O`, and the flags name the LITTLE core of the board's `-mcpu` as the target CPU, and no other
