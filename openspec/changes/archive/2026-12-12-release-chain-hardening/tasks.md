# Tasks

## 1. The workflows (design D1, D2, D3)

- [x] 1.1 Every action pinned to a commit with its release as a comment; `.github/dependabot.yml` for the workflows and every local action, weekly, grouped, a seven-day cooldown.
- [x] 1.2 `.github/actions/nix`: `cachix/install-nix-action`, KVM off.
- [x] 1.3 `persist-credentials: false` on every checkout; the bump's checkout without its push token, which only the step that pushes gets; `scripts/bump-open.sh` gives it to git through a credential helper.
- [x] 1.4 `build.yml`: sign and publish check out main's code (`&main-code`); publish reads the built commit's `upstream.lock` with `--lock`.

  Verify: actionlint passes; `tests/build/test_ci.py` and `tests/release/` read the workflows; `git credential fill` through the helper gives the token, and `.git/config` holds none.

## 2. Each build signed as a release (design D5)

- [x] 2.1 `scripts/release-sign.sh`: `--channel` and `--sequence`, signed into every manifest; `scripts/lib/manifest.sh` `release_check`.
- [x] 2.2 `scripts/release-publish.sh`: channel and sequence from the manifests, one release across boards, the branch's channel on an upload, the tag ending with the sequence, `--lock`; `--prerelease` and `--run` gone.
- [x] 2.3 `orbyt-sync`: the manifest helper's `admit`, for a verified release and for a kept one; `PKG_RELEASE` 7.

  Verify: the helper under nixpkgs' ucode admits and refuses as D5 says; `tests/release/` in CI.

## 3. Reviewed sources (design D4)

- [x] 3.1 `upstream.lock`: the fifth column; `scripts/upstream-bump.sh`: weekly sources, `--source <name>`; `scripts/lib/upstream.sh`: the `bump` field.

  Verify: `tests/release/test_upstream_bump.py`.

## 4. config-push and the private repository (design D6, D7)

- [x] 4.1 `scripts/config-trust.sh` and `just config-trust`; `scripts/config-push.sh` checks the pinned key on every connection, unsets the work volume, checks the login server and the share users, takes Pods as `*.yaml.enc`.
- [x] 4.2 `scripts/config-push.d/device.uc`: no system account as a share user; Tailscale's key removed once its login succeeded.
- [x] 4.3 `scripts/config-init.d/gitignore` an allow-list; the same in the private repository.

  Verify: `device.uc` compiles under nixpkgs' ucode with stand-in modules; jq's checks refuse and pass the values D6 names; a scratch repository adds only the allowed files; `tests/ops/test_config_push.py` in CI.

## 5. Rules of main and the release tags (design D8)

- [x] 5.1 `scripts/github-audit.sh` reads main's rules and the tag rulesets back; `tests/unit/test_github_audit.py`.
- [x] 5.2 `docs/release-flow.md`: the settings, those the audit reads back and those only the maintainer can (main's bypass for pull requests alone, SHA pinning required once this change is on main, the workflows' read-only token).

  Verify: the unit tests pass; `just github-audit` passes once the settings are made.

## 6. Documents

- [x] 6.1 `docs/ci.md`, `docs/release-flow.md`, `docs/upstream-lock.md`, `docs/ops.md`.

  Verify: `just check` passes; `openspec validate --all --strict` passes.
