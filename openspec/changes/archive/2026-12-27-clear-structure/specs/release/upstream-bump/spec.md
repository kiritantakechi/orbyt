# Spec Delta

## MODIFIED Requirements

### Requirement: Every pull request drilled
Every pull request SHALL run the upgrade drill of every board, as a suite of its system tests: from the latest stable release to the pull request's build, signed with the run's own test keys, which the drill base trusts for the drill. The drill check SHALL require each to pass.

#### Scenario: A pull request's drill
- **WHEN** a pull request's run has built its boards
- **THEN** each board's drill upgrades the drill base to the pull request's build, signed with the run's test keys, and the drill check requires it to pass
