# Spec Delta

## ADDED Requirements

### Requirement: The locks proposed weekly
Dependabot SHALL propose, once a week and each in one pull request, newer inputs of the flake (`flake.lock`) and newer packages of the tests (`tests/uv.lock`), as for the actions, each at least seven days old. `upstream.lock` SHALL move by the weekly bump alone (release/upstream-bump).

#### Scenario: Dependabot's updates of the locks
- **WHEN** Dependabot's configuration is inspected
- **THEN** it watches the flake at the repository's root and the tests' project in `tests/`, weekly, every dependency of each in one group, with a cooldown of at least seven days
