# Spec Delta

## MODIFIED Requirements

### Requirement: One pinned Nix in every job
Every job of the workflows SHALL install Nix through one definition, which pins the installing action to a commit that names the release of Nix and its installer's checksum, so that what runs with the release keys, and every build, gets a known Nix from an installer checked before it runs.

#### Scenario: Installer of every job
- **WHEN** the workflows' jobs are inspected
- **THEN** each installs Nix through the one definition, which names the installing action by a commit and sets no installer of its own

## ADDED Requirements

### Requirement: Every action pinned to a commit
Every action that the workflows and the repository's own actions use SHALL be named by a full commit SHA, with its release as a comment, so that no tag that someone else moves changes what runs. Dependabot SHALL propose their updates weekly, for the workflows and every local action, each release at least seven days old.

#### Scenario: Actions the workflows use
- **WHEN** the workflows, the repository's own actions and Dependabot's configuration are inspected
- **THEN** every action from outside the repository is named by a 40-character commit SHA with its release as a comment, and Dependabot watches the workflows and every local action with a cooldown of at least seven days

### Requirement: No credential left in a checkout
Every checkout of the workflows SHALL leave no credential in the repository's git configuration, so that no later step, build script or test reads a token from it. A step that pushes SHALL be the only step given its token.

#### Scenario: Checkouts of the workflows
- **WHEN** the workflows' checkout steps are inspected
- **THEN** each sets `persist-credentials` to false and passes no token
