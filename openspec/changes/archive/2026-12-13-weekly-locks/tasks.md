# Tasks

## 1. Dependabot (design D1)

- [x] 1.1 Add the `nix` and `uv` entries to `.github/dependabot.yml`, configured as the actions'.

  Verify: `test_the_locks_are_proposed_weekly` passes.

- [x] 1.2 `docs/ci.md` says what Dependabot proposes.

  Verify: the CI page names the three kinds of update.

## 2. Verification

- [x] 2.1 Dependabot's first run on main.

  Verify: Dependabot's log for `nix` and `uv` shows no configuration error. Runs 49058201826 and 49058201832 on 8d1a6bb checked every flake input and every package of `tests/uv.lock`; the cooldown held back two nixpkgs heads and one nixpkgs-unstable head.
