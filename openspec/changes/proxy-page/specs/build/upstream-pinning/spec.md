# Spec Delta

## MODIFIED Requirements

### Requirement: Upstream sources pinned to commits
The upstream repositories, openwrt, packages and luci, SHALL be fetched by the URL and commit SHA recorded in `upstream.lock`. Builds MUST NOT use a branch HEAD or the current target of a tag.

#### Scenario: Same lock yields same sources
- **WHEN** sources are fetched at different times on different machines from the same `upstream.lock`
- **THEN** the commit SHAs checked out for every repository the lock pins match the lock

#### Scenario: Feeds configuration pinned to commits
- **WHEN** the feeds configuration is generated
- **THEN** every feed entry carries the commit SHA from the lock and references no branch name

### Requirement: Patches in their upstream's form
A patch of the openwrt, packages or luci series SHALL keep OpenWrt's limits: a subject of 60 characters at most and message lines of 75, trailers aside; a backport keeps upstream's message. A package patch that a series patch adds SHALL be in the form `make package/<name>/refresh` writes, under a git-am header (From, Date, Subject), without git's `diff --git` and `index` lines.

#### Scenario: A subject past OpenWrt's limit
- **WHEN** a patch of those series, not a backport, has a subject longer than 60 characters or a message line other than a trailer longer than 75
- **THEN** the checks fail and name the patch

#### Scenario: A package patch not in refresh form
- **WHEN** a package patch that a series patch adds lacks its From, Date or Subject header, or carries a `diff --git` or `index` line
- **THEN** the checks fail and name the series patch and the package patch
