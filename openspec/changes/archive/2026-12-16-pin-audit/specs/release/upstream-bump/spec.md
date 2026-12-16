# Spec Delta

## ADDED Requirements

### Requirement: A weekly report of the other pins
Each week the bump SHALL report every pin upstream.lock does not hold against upstream's: a feed source against its repository's newest tag of its form, a pin that follows honk's against honk's, Rust against its newest release, a reviewed source against its head. The report SHALL be in the run's summary, and below the bump's pull request text when upstream moved. A repository that cannot be read SHALL be reported as such and fail nothing.

#### Scenario: A pin behind upstream
- **WHEN** a pinned source has a newer tag of its form
- **THEN** the report marks it behind and names that tag; a release pin ignores newer pre-releases

#### Scenario: A pin that follows honk's
- **WHEN** doona's pin differs from what honk's pinned tag names
- **THEN** the report marks it as differing from honk's, whatever doona's newest tag is

#### Scenario: The report in the bump's pull request
- **WHEN** the weekly bump runs
- **THEN** the report is in the run's summary, and below the pull request's text when upstream moved
