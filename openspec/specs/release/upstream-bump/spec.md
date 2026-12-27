# release/upstream-bump Specification

## Purpose
Defines the weekly cadence for tracking upstream main: a bot opens a PR to update the lock file, CI builds and signs a candidate, and the PR is merged only after the candidate passes an upgrade drill in the emulator.

## Requirements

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

#### Scenario: A source that cannot be read
- **WHEN** one of the sources cannot be read while others have new commits
- **THEN** the bot's run fails and names it, the lock stays as it was, and no PR is opened

### Requirement: A weekly report of the other pins
Each week the bump SHALL report each pin that neither upstream.lock holds nor Dependabot proposes against upstream's: a feed source against its newest tag of its form, its branch's head if pinned to a commit, or npm's latest version; a follower (of honk's pins, a submodule, a `packageManager`, OpenWrt's package of a tool) against its leader. The report SHALL be in the run's summary, and below the bump's pull request text when upstream moved. What is not read SHALL be named and fail nothing.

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

#### Scenario: A package of npm's
- **WHEN** npm's registry names a newer latest version of a package a feed source takes from it
- **THEN** the report marks the pin behind and names that version

#### Scenario: A tool of OpenWrt's
- **WHEN** a tool the host takes is pinned to another revision than the package of it in the pinned OpenWrt fetches
- **THEN** the report marks it as differing from that package

#### Scenario: The report in the bump's pull request
- **WHEN** the weekly bump runs
- **THEN** the report is in the run's summary, and below the pull request's text when upstream moved

### Requirement: A bump pushed with a token that starts workflows
The bot SHALL push the bump branch, and open the PR, with a token whose pushes and PRs start workflows, given to that step alone, so that the branch's build and the PR's check run on their own; without such a token it MUST stop before it pushes, naming the token. A PR that cannot be opened SHALL leave the branch's build running and fail the bot's run naming why.

#### Scenario: The PR cannot be opened
- **WHEN** the bot pushes a bump branch but may not open PRs
- **THEN** the branch's build runs, and the bot's run fails, saying that it may not open the PR

#### Scenario: No token that starts workflows
- **WHEN** the bot finds updates but has no token whose pushes start workflows
- **THEN** it pushes nothing and opens no PR, and its run fails naming the token it needs

### Requirement: Fail clearly when patches do not apply
If patches fail to apply after a bump, the PR's CI SHALL fail and name the conflicting patch file in the result. When the failing patch applies in reverse, because upstream has made its change, the result SHALL say so, so that the patch is dropped rather than refreshed.

#### Scenario: BBRv3 patch conflict
- **WHEN** a BBRv3 patch fails to apply after a bump
- **THEN** the PR check fails, and the failure message names the conflicting patch file

#### Scenario: Upstream made a patch's change
- **WHEN** a patch fails to apply after a bump because upstream made the same change
- **THEN** the PR check fails, and the failure message names the patch and says that upstream has its change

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

### Requirement: The drill's check from the bump branch's own run
Every commit pushed to a bump branch SHALL start the bump branch's own run, which builds, tests, signs and drills it, and whose check is the PR's. The run of a bump PR's pull request event, which cannot sign, SHALL build nothing and MUST NOT report the check, whatever its outcome: a check that did not run counts as passed, and two checks of the name could disagree.

#### Scenario: The PR's own run of a bump
- **WHEN** a commit is pushed to a bump PR, which runs the build for the PR
- **THEN** that run builds nothing and reports no upgrade-drill check, so the PR waits for the bump branch's own run

#### Scenario: A commit pushed to a bump branch
- **WHEN** the maintainer pushes a commit to a bump branch
- **THEN** the bump branch's own build runs on that commit without being started by hand, and its upgrade-drill check is the PR's

### Requirement: Every pull request drilled
Every pull request SHALL run the upgrade drill of every board, as a suite of its system tests: from the latest stable release to the pull request's build, signed with the run's own test keys, which the drill base trusts for the drill. The drill check SHALL require each to pass.

#### Scenario: A pull request's drill
- **WHEN** a pull request's run has built its boards
- **THEN** each board's drill upgrades the drill base to the pull request's build, signed with the run's test keys, and the drill check requires it to pass
