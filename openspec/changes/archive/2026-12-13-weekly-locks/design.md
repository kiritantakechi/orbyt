# Design

## Context

- `upstream.lock` is Orbyt's own format, which only the weekly bump (`scripts/upstream-bump.sh`) reads; its sources move as the lock marks them, weekly or after a review (release-chain-hardening D4).
- The actions are Dependabot's since release-chain-hardening: weekly, grouped, a cooldown of seven days.
- `flake.lock` is Nix's and `tests/uv.lock` uv's: formats that Dependabot reads (`nix`, `uv`). The tests' lock already takes no release younger than a week (`exclude-newer`, python-hygiene D3).

## Goals / Non-Goals

**Goals:**
- Every pin that moves on its own is proposed weekly, without anyone remembering it.
- One mechanism for the formats Dependabot reads, configured alike.

**Non-Goals:**
- `upstream.lock`: Dependabot cannot read it; the weekly bump stays.
- Merging Dependabot's pull requests by itself: each is a change whose build and checks run, merged by the maintainer.

## Decisions

### D1. Dependabot for the flake and the tests, as for the actions

Two entries beside the actions': `nix` at `/` and `uv` at `/tests`, weekly on Monday, a cooldown of seven days, one group of every dependency each, commit prefixes `flake` and `tests` after the areas they change. Alternatives: extending the weekly bump to run `nix flake update` and `uv lock --upgrade` would put three kinds of change in one pull request, where a host compiler that breaks a tool and an upstream patch that no longer applies would fail the same run; and it would be a second mechanism for what Dependabot does already for the actions.

### D2. A new nixpkgs builds the host stage anew

The toolchain key names the environment (nixpkgs-2605 D4), so the flake's pull request builds the host stage anew, about 3 hours, and main's run after it again. Weekly, as the bump's own toolchain changes already do.

## Risks / Trade-offs

- [Dependabot's uv is older than the lock's format] → Its update fails in Dependabot's log and opens no pull request; the lock moves by hand until it catches up.
- [Three pull requests on a Monday, each a full build] → They run in parallel; each cancels only its own earlier runs.
