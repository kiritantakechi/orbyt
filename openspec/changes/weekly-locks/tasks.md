# Tasks

## 1. Dependabot (design D1)

- [x] 1.1 Add the `nix` and `uv` entries to `.github/dependabot.yml`, configured as the actions'.

  Verify: `test_the_locks_are_proposed_weekly` passes.

- [x] 1.2 `docs/ci.md` says what Dependabot proposes.

  Verify: the CI page names the three kinds of update.

## 2. Verification

- [ ] 2.1 Dependabot's first run on main.

  Verify: Dependabot's log for `nix` and `uv` shows no configuration error.
