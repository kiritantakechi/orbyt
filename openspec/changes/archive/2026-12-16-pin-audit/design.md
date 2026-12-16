# Design

## Context

- Pins upstream.lock does not hold: `feed/*/*/Makefile` fetch GitHub archives by tag (`codeload.github.com/<owner>/<repo>/tar.gz/[refs/tags/]<lead>$(<VARIABLE>)`), doona's Makefile names pnpm's version, `patches/packages/*-rust-update-to-<version>.patch` moves Rust, and upstream.lock's `reviewed` sources move by hand.
- docs/supply-chain/honk.md requires doona's version to be honk's `DOONA_VERSION` and bpf-linker's honk's `BPF_LINKER_VERSION` (`.github/ci/pins.env` at honk's tag), and pnpm the `packageManager` of doona's `package.json`.
- Dependabot already proposes the flake's inputs, the tests' packages and the actions, with a cooldown of a week.

## Decisions

### D1. One script reads the pins where they are

`scripts/pin-audit.sh [--root <dir>] [--into <file>]` finds the feed's sources by their codeload URLs, so a new feed package with a GitHub tag joins the report without being listed. The pins that follow another are the script's one list (`FOLLOWING_HONK`), as the policy names them. Upstream's newest tag is the version-sorted newest of the tags with the pin's form: the same text before the version, and a pre-release (a version with a `-`) only when the pin is one; a `~` in place of the `-` sorts a pre-release before its release. A behind row names the newer tag's commit date, against the week's cooldown. GitHub is read over git (`ls-remote`, shallow fetches of a tag), which needs no token and lets the tests stand in local repositories through `url.<base>.insteadOf`.

Alternatives: a list of the pins in a file of its own would repeat the Makefiles; GitHub's API pages its tags in no version order and needs a token for its rate limit.

### D2. The bump's run reports it

bump.yml's step after the bump runs `just pin-audit --into <the pull request's text>`, its output appended to the run's summary. With `--into` the script also writes the report below the text the file holds, when the bump wrote one: the step is one command, as the bump's others are, and the tests run the script itself. The report never fails the run: it is read by the maintainer, and each pin moves by a pull request of its own, through the reviews docs/supply-chain names.

## Risks / Trade-offs

- A week with no upstream move puts the report in the run's summary alone. Upstream moves almost every week.
- Tags are taken as releases: a repository that tags something else with a version's form would show it as newer. The report is for reading, so a wrong row costs a look.
