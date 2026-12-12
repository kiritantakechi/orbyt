# Spec Delta

## MODIFIED Requirements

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
