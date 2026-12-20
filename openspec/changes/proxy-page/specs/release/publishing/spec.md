# Spec Delta

## MODIFIED Requirements

### Requirement: Traceable release notes
The Release notes SHALL list the SHA of every repository in the `upstream.lock` used for this build, in the lock's order, and the patch queue hash. Publishing SHALL read the lock of the commit built, not of the code that publishes, and MUST fail when that lock is not the one the builds were made from.

#### Scenario: View release notes
- **WHEN** the notes of a Release are opened
- **THEN** the SHA of every repository `upstream.lock` pins (openwrt, packages and luci) and the patch queue hash are visible

#### Scenario: A lock that is not the builds'
- **WHEN** publishing runs with an `upstream.lock` other than the one in the builds' manifests
- **THEN** publishing fails and no Release is created

#### Scenario: The lock of the commit built
- **WHEN** main's code publishes the build of a branch whose `upstream.lock` moved
- **THEN** the notes list the SHAs of the branch's lock
