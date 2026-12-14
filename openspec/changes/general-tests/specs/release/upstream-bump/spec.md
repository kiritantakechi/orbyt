# Spec Delta

## ADDED Requirements

### Requirement: Every pull request drilled
Every pull request SHALL run the upgrade drill of every board, from the latest stable release to the pull request's build, signed with the run's own test keys, which the drill base trusts for the drill. The drill check SHALL require each to pass.

#### Scenario: A pull request's drill
- **WHEN** a pull request's run has built and tested its boards
- **THEN** each board's drill upgrades the drill base to the pull request's build, signed with the run's test keys, and the drill check requires it to pass

## MODIFIED Requirements

### Requirement: A bump merged only after its upgrade drill
A bump PR SHALL carry a required check, "upgrade drill", which runs the drill in the emulator for every board. It passes only when, on every board, the new slot passes the health check and is confirmed, the configuration is still present, and the router is as a fresh install of the candidate with the same configuration leaves it, apart from the values a first boot generates. When it does not pass, the PR MUST NOT be merged.

#### Scenario: Candidate fails the health check
- **WHEN** the candidate boots in the drill of a board and never passes the health check
- **THEN** that board's device in the drill automatically returns to its original slot, the check fails, and the PR cannot be merged

#### Scenario: Drill passes
- **WHEN** the candidate passes the health check in every board's drill and is confirmed, all pushed configuration is still present, and each board's router, reset to factory and given the same configuration, returns to the uci options, enabled and running services, listening ports and accounts it had after the upgrade
- **THEN** the check passes and the PR can be merged

### Requirement: The drill from the latest stable release
For every board, the upgrade drill SHALL:
1. boot the factory image of the board's latest stable release, as the board's manifest in that release names it and matching it; while no stable release carries the board, the candidate's own factory image;
2. push a test configuration as a router in use has it;
3. sync this signed candidate;
4. write it to the inactive slot with the upgrade command, and reboot.

#### Scenario: Drill base of each board
- **WHEN** the latest stable release carries one board and not another, and the drill runs for both
- **THEN** the first board's drill boots the factory image its manifest in that release names, and the other board's boots the candidate's own

#### Scenario: Drill base cannot be had
- **WHEN** the latest stable release cannot be looked up, or its factory image of a board does not match the board's manifest
- **THEN** that board's drill fails, rather than start from another image
