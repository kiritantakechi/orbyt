# Proposal

## Why

On 2026-12-13 the maintainer asked where Orbyt could still be modernized ("你觉得现在哪里还有可以现代化升级的") and chose every proposal of the survey, each in a pull request of its own ("11 项全部做"). This change is the seventh: a weekly report of the pins nothing moves on its own.

The weekly bump moves upstream.lock, and Dependabot the flake, the tests' Python packages and the actions. The rest are pinned by hand and found behind only when someone looks: the feed's sources (honk, einat, bpf-linker, doona, the zsh plugins), pnpm, Rust (packages patch 0011), and the daeuniverse feed, which moves only after a review. Some of these must not simply move to upstream's newest: doona and bpf-linker follow what honk pins (docs/supply-chain/honk.md), pnpm what doona names.

## What Changes

- **`just pin-audit`** (`scripts/pin-audit.sh`) prints a Markdown table with a row for every such pin: ours, upstream's, and whether it is current, behind (with the date of the newer tag) or differing from its leader's. It reads GitHub over git alone, without a token. A repository it cannot read is reported and fails nothing.
- **The bump workflow** runs it after the bump (`just pin-audit --into <file>`): the report goes into the run's summary every week, and below the pull request's text when upstream moved.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release/upstream-bump`: a weekly report of the other pins (new requirement).

## Impact

- `scripts/pin-audit.sh`, `justfile` (`pin-audit`), `.github/workflows/bump.yml` (the step "Audit the other pins").
- `tests/release/test_upstream_bump.py`: a test for each scenario, against local stand-ins of GitHub's repositories.
- `docs/upstream-lock.md`, `docs/release-flow.md`, `docs/ci.md`: the other pins and the report.
- CI: a script changes, so the pull request runs the full build; the check job runs the new tests. The weekly bump runs the audit from then on.
