# Spec Delta

## ADDED Requirements

### Requirement: The DERP server's keys through a power cut
Each file that the DERP server keeps across restarts—its node key, and its self-signed certificate with its key—SHALL be written to the disk in full before it takes its name, so that a power cut at any moment leaves the file complete or absent.

#### Scenario: A power cut as the keys are made
- **WHEN** power is lost while the DERP server's first start writes its keys
- **THEN** the next start finds each key complete or absent, makes the absent ones, and serves
