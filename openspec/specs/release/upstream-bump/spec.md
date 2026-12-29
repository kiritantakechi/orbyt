# release/upstream-bump Specification

## Purpose
Automate weekly tracking of upstream `openwrt`, `packages`, and `luci` branches: open an `upstream.lock` pull request with commit summaries and a comprehensive pin-drift report, build and sign a release candidate, and gate merging on full emulator upgrade drills across all boards.

## Requirements

### Requirement: A weekly PR that moves the lock
Once a week, the automated bump workflow SHALL check the upstream default branches tracked in `upstream.lock`. Whenever new upstream commits exist, it SHALL open a pull request updating `upstream.lock` with old/new SHAs and commit summaries; when nothing moved, it MUST NOT open a PR. Re-running on a day whose bump branch already exists MUST preserve any commits added to that branch and open its PR only if missing.

#### Scenario: Upstream has updates
- **WHEN** the scheduled weekly check finds new commits in one or more tracked upstream repositories
- **THEN** a pull request updating `upstream.lock` is opened containing old/new SHAs and upstream commit summaries

#### Scenario: Upstream has no updates
- **WHEN** the scheduled weekly check finds zero new commits across all tracked repositories
- **THEN** no branch is pushed and no pull request is opened

#### Scenario: Bump run again
- **WHEN** the bump workflow re-runs on the same date after extra fixup commits were pushed to that day's bump branch
- **THEN** those branch commits remain untouched and the bot creates the PR if none exists yet

#### Scenario: A source that cannot be read
- **WHEN** querying one upstream repository fails while sibling repositories have new commits
- **THEN** the bump job fails naming the unreachable repository, leaves `upstream.lock` unchanged, and opens no PR

### Requirement: A weekly report of the other pins
Each weekly bump SHALL audit pins outside `upstream.lock` and Dependabot: `feed/` sources against their latest matching release tag, default-branch `HEAD` (for commit pins), or `npm` `latest`; and follower pins (`honk`-coupled crates, submodules, `packageManager`, and host OpenWrt tools) against their leader. The report SHALL appear in the run summary and bump PR body, naming unread sources without failing.

#### Scenario: A pin behind upstream
- **WHEN** a tag-pinned feed package has a newer matching upstream release tag
- **THEN** the audit marks the pin behind and names the newer release tag while ignoring prerelease tags

#### Scenario: A pin to a commit
- **WHEN** a commit-pinned feed source lags behind its upstream default-branch `HEAD`
- **THEN** the audit marks the pin behind and reports the newer `HEAD` SHA

#### Scenario: A pin that follows honk's
- **WHEN** `doona`'s pinned revision diverges from the commit/tag referenced by `honk`'s pinned tag
- **THEN** the audit flags `doona` as out of sync with `honk` regardless of `doona`'s standalone latest tag

#### Scenario: A pin that follows a submodule
- **WHEN** a secondary source archive tracking an upstream git submodule differs from the submodule commit recorded by the primary source
- **THEN** the audit flags the drift against that recorded submodule commit regardless of the submodule's branch `HEAD`

#### Scenario: A package of npm's
- **WHEN** the `npm` registry publishes a newer `latest` version of a package pinned by a `feed/` Makefile
- **THEN** the audit marks the pin behind and names the newer `npm` version

#### Scenario: A tool of OpenWrt's
- **WHEN** a host tool pin in `nix/` diverges from the package revision/source packaged by the pinned OpenWrt commit
- **THEN** the audit flags the host tool as diverging from OpenWrt's package

#### Scenario: The report in the bump's pull request
- **WHEN** the weekly bump workflow completes
- **THEN** the pin audit table appears in the workflow step summary and is appended to the bump PR description whenever `upstream.lock` moved

### Requirement: A bump pushed with a token that starts workflows
The bump workflow SHALL push bump branches and open pull requests using a step-scoped token whose events trigger downstream GitHub Actions workflows so branch builds and PR checks start automatically. If no workflow-triggering token is configured, the bot MUST abort before pushing and name the missing secret; if branch push succeeds but PR creation is denied, the branch build SHALL continue while the bump job fails explaining why.

#### Scenario: The PR cannot be opened
- **WHEN** the bump token has permission to push the bump branch but lacks pull-request creation permission
- **THEN** the pushed branch triggers its build workflow while the bump job exits nonzero reporting the PR permission error

#### Scenario: No token that starts workflows
- **WHEN** upstream updates exist but the workflow-triggering token secret is unset
- **THEN** nothing is pushed, no PR is opened, and the job fails naming the required token secret

### Requirement: Fail clearly when patches do not apply
Whenever an upstream bump causes any patch in `patches/` to conflict, CI SHALL fail and report the exact conflicting patch path. If the failing patch applies cleanly in reverse (`git apply -R`), the diagnostic SHALL explicitly report that upstream already integrated an equivalent change so maintainers drop the patch rather than refreshing it.

#### Scenario: BBRv3 patch conflict
- **WHEN** a BBRv3 kernel patch fails to apply cleanly after an upstream bump
- **THEN** CI fails and identifies the exact conflicting patch file

#### Scenario: Upstream made a patch's change
- **WHEN** a patch fails forward application after an upstream bump because upstream merged the same change (so reverse application succeeds)
- **THEN** CI fails naming the patch and noting that its change is already present upstream

### Requirement: A bump merged only after its upgrade drill
Every bump PR SHALL enforce a required `upgrade-drill` status check across all supported boards in QEMU. The check SHALL pass strictly when every board boots the upgraded slot, passes `orbyt-healthcheck` to confirm the slot, retains all pushed runtime settings, and matches the UCI state, enabled/running services, listening sockets, and system accounts of a fresh candidate install given identical configuration (ignoring first-boot-generated secrets/keys).

#### Scenario: Candidate fails the health check
- **WHEN** a candidate build boots during a board's upgrade drill and fails post-boot health verification
- **THEN** the emulated router rolls back automatically to its prior slot, `upgrade-drill` fails, and branch protection blocks merging

#### Scenario: Drill passes
- **WHEN** every board confirms the candidate slot, preserves all pushed settings, and matches a freshly flashed and identically configured candidate across UCI options, services, listening ports, and accounts
- **THEN** `upgrade-drill` passes and the bump PR becomes eligible to merge

### Requirement: The drill from the latest stable release
For each board, the emulator upgrade drill SHALL:
1. boot the factory image from the latest published stable Release matching that release's signed board manifest (falling back to the candidate's own factory image only when no stable Release carries that board yet);
2. apply a representative production-like configuration via `config-push`;
3. synchronize the signed candidate via `orbyt-sync`;
4. flash the inactive slot via `orbyt-update` and reboot into it.

#### Scenario: Drill base of each board
- **WHEN** the latest stable Release includes board A but predates board B, and upgrade drills run for both
- **THEN** board A's drill boots the manifest-verified stable factory image while board B's drill boots the candidate's own factory image

#### Scenario: Drill base cannot be had
- **WHEN** querying the latest stable Release fails or a board's downloaded stable factory image mismatches its manifest checksum
- **THEN** that board's upgrade drill fails immediately rather than substituting another baseline image

### Requirement: The drill's check from the bump branch's own run
Pushing any commit to a bump branch SHALL trigger a branch `push` build run that compiles, tests, signs, and upgrade-drills the candidate, publishing the authoritative `upgrade-drill` check on that commit. Any `pull_request`-event run on a bump branch (which lacks signing access) SHALL skip building and MUST NOT emit an `upgrade-drill` check run so skipped checks cannot shadow or conflict with the signed branch run.

#### Scenario: The PR's own run of a bump
- **WHEN** a commit is pushed to an open bump PR triggering a `pull_request` workflow event
- **THEN** that `pull_request` run skips firmware builds and emits no `upgrade-drill` check, leaving the PR gated on the `push` run's `upgrade-drill` check

#### Scenario: A commit pushed to a bump branch
- **WHEN** a maintainer pushes a fixup commit directly to a bump branch
- **THEN** the branch's `push` workflow builds automatically without manual dispatch and reports `upgrade-drill` onto the PR

### Requirement: Every pull request drilled
Non-bump pull requests SHALL also execute the full multi-board emulator upgrade drill as part of system tests—upgrading from the latest stable Release baseline (temporarily trusting ephemeral per-run test signing keys) into the PR's test-signed build—and require every board's drill to pass.

#### Scenario: A pull request's drill
- **WHEN** a regular pull request completes its board firmware builds
- **THEN** each board's drill upgrades the stable baseline into the ephemeral-key-signed PR build and gates the `upgrade-drill` check on full completion
