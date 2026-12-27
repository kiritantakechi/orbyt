# Spec Delta

## ADDED Requirements

### Requirement: A scenario's test in its capability's place
The test of a scenario SHALL live in the module of its capability, `tests/<domain>/test_<capability>.py`, or, where the capability's tests are several modules, in the one for its topic, `tests/<domain>/<capability>/test_<topic>.py`. A capability's tests SHALL be one module or a directory of them, not both.

#### Scenario: A test in another capability's module
- **WHEN** a test names a scenario of a capability other than its module's, or a capability has both a module and a directory
- **THEN** the coverage check fails and names the test or the capability
