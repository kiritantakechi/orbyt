# Spec Delta

## ADDED Requirements

### Requirement: A weekly PR that moves the lock
The bot SHALL check the main branches of `upstream.lock`'s sources once a week. When they have updates, it SHALL open a PR that updates the lock, with the old and new SHAs and a summary of the upstream commits; with none, it MUST NOT open a PR. A run on a day whose branch exists MUST NOT change the branch, and SHALL open the PR it lacks.

#### Scenario: Upstream has updates
- **WHEN** the weekly check runs and upstream has new commits
- **THEN** a PR that updates `upstream.lock` appears, with the old and new SHAs and a summary of the upstream commits in its description

#### Scenario: Upstream has no updates
- **WHEN** the weekly check runs but none of the repositories has new commits
- **THEN** no PR is opened

#### Scenario: Bump run again
- **WHEN** the bot runs again on a day whose bump branch exists, with commits on it the bot did not make
- **THEN** the branch keeps its commits, and the bot opens its PR if it has none

## MODIFIED Requirements

### Requirement: A weekly report of the other pins
Each week the bump SHALL report each pin outside upstream.lock against upstream's: a feed source against its newest tag of its form, or its branch's head when pinned to a commit; a follower (of honk's pins, a submodule, a `packageManager`) against its leader; Rust against its newest release. The report SHALL be in the run's summary, and below the bump's pull request text when upstream moved. A repository not read SHALL be reported as such and fail nothing.

#### Scenario: A pin behind upstream
- **WHEN** a pinned source has a newer tag of its form
- **THEN** the report marks it behind and names that tag; a release pin ignores newer pre-releases

#### Scenario: A pin to a commit
- **WHEN** a source pinned to a commit is behind its default branch's head
- **THEN** the report marks it behind and names that head

#### Scenario: A pin that follows honk's
- **WHEN** doona's pin differs from what honk's pinned tag names
- **THEN** the report marks it as differing from honk's, whatever doona's newest tag is

#### Scenario: A pin that follows a submodule
- **WHEN** a source that is a submodule of its package's first differs from the commit that source names for it
- **THEN** the report marks it as differing from that commit, whatever the submodule's head is

#### Scenario: The report in the bump's pull request
- **WHEN** the weekly bump runs
- **THEN** the report is in the run's summary, and below the pull request's text when upstream moved

## REMOVED Requirements

### Requirement: A weekly PR when upstream has updates
**Reason**: No source of the lock is marked reviewed since daeuniverse's feed went, so all of them move with the weekly bump and the mark goes.
**Migration**: "A weekly PR that moves the lock" keeps the weekly bump. A source that needs a review comes back with the mark.
