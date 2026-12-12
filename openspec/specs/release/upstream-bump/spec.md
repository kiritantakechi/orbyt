# release/upstream-bump Specification

## Purpose
Defines the weekly cadence for tracking upstream main: a bot opens a PR to update the lock file, CI builds and signs a candidate, and the PR is merged only after the candidate passes an upgrade drill in the emulator.

## Requirements

### Requirement: A weekly PR when upstream has updates
The bot SHALL check the main branches of the sources `upstream.lock` marks weekly (openwrt, packages and luci) once a week. When they have updates, it SHALL open a PR that updates the lock, with the old and new SHAs and a summary of the upstream commits; with none, it MUST NOT open a PR. A run on a day whose branch exists MUST NOT change the branch, and SHALL open the PR it lacks. A source marked reviewed SHALL move only when named.

#### Scenario: Upstream has updates
- **WHEN** the weekly check runs and upstream has new commits
- **THEN** a PR that updates `upstream.lock` appears, with the old and new SHAs and a summary of the upstream commits in its description

#### Scenario: Upstream has no updates
- **WHEN** the weekly check runs but none of the repositories has new commits
- **THEN** no PR is opened

#### Scenario: Bump run again
- **WHEN** the bot runs again on a day whose bump branch exists, with commits on it the bot did not make
- **THEN** the branch keeps its commits, and the bot opens its PR if it has none

#### Scenario: A source that moves after a review alone
- **WHEN** the weekly check runs and a source marked reviewed, such as daeuniverse's feed, has new commits
- **THEN** the bump leaves it where it is, and it moves when the bump is run for that source by name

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
A bump PR SHALL carry a required check, "upgrade drill", which runs the drill in the emulator, for every board. The check passes only when, on every board, the new slot passes the health check and is confirmed, and the configuration is still present. When the check does not pass, the PR MUST NOT be merged.

#### Scenario: Candidate fails the health check
- **WHEN** the candidate boots in the drill of a board and never passes the health check
- **THEN** that board's device in the drill automatically returns to its original slot, the check fails, and the PR cannot be merged

#### Scenario: Drill passes
- **WHEN** the candidate passes the health check in every board's drill and is confirmed, and all pushed configuration is still present
- **THEN** the check passes and the PR can be merged

### Requirement: The drill from the latest stable release
For every board, the upgrade drill SHALL:
1. boot the factory image of the board's latest stable release, as the board's manifest in that release names it and matching it; while no stable release carries the board, the candidate's own factory image;
2. push a test configuration;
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
