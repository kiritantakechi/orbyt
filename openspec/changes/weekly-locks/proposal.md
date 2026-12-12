# Proposal

## Why

Of the pins that move on their own, the weekly bump moves `upstream.lock` and Dependabot the workflows' actions (release-chain-hardening D1). The flake's inputs (`flake.lock`) and the tests' Python packages (`tests/uv.lock`) moved only when someone moved them by hand. nixpkgs-2611 found the stable branch three weeks from its end of life, and ruff and ty several releases behind. Dependabot updates Nix flakes, since 2026-04, and uv projects.

## What Changes

- `.github/dependabot.yml` gains the `nix` ecosystem, for the flake's inputs, and `uv`, for `tests/`: as for the actions, weekly on Monday, one group each and one pull request, with a cooldown of seven days.
- Its header says what it covers: every pin that moves on its own, except `upstream.lock`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: a new requirement, "The locks proposed weekly".

## Impact

- `.github/dependabot.yml`; `tests/build/test_ci.py` reads Dependabot's configuration through one helper for the actions and the locks.
- `docs/ci.md`.
- Up to three Dependabot pull requests a week. The flake's rebuilds the host stage (about 3 hours), as any new nixpkgs does.
