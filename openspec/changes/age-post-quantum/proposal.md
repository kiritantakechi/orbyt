# Proposal

## Why

On 2026-12-13 the maintainer asked where Orbyt could still be modernized ("你觉得现在哪里还有可以现代化升级的") and chose every proposal of the survey, each in a pull request of its own ("11 项全部做"). This change is the eleventh's part in this repository: the private configuration's secrets encrypted to a post-quantum age recipient.

age 1.4 makes a hybrid key of ML-KEM-768 and X25519 by default, so a recording of the encrypted secrets made now stays closed to a future quantum computer. The flake has had age 1.4 since nixos-26.11, but age 1.3, the flake's before, makes an X25519 key unless told: the maintainer's own move of the configuration repository, from a checkout of 2026-12-10, made a classical key. config-init made its key where only Linux's sops looks by default, and nothing said how a repository moves to a new kind of key.

## What Changes

- **config-init asks for a post-quantum key by name** (`age-keygen -pq`), and makes it where sops looks for it on the workstation's system: `$SOPS_AGE_KEY_FILE`, else `$XDG_CONFIG_HOME`, else `~/Library/Application Support` on macOS and `~/.config` elsewhere.
- **A key file of several keys** gives its first post-quantum one; **one without a post-quantum key** still makes a repository, encrypted to its first key, and config-init says that the secrets are encrypted to X25519 alone.
- **docs/ops.md** says how a repository moves to a post-quantum key: the new recipient, `sops updatekeys` and `sops rotate` on every file, no file naming the old recipient, the old key kept offline for the history. The examples keep both repositories under `~/Projects`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ops/config-push`: a post-quantum key where sops reads it (new requirement).

## Impact

- `scripts/config-init.sh`; `tests/ops/test_config_push.py`: a test for each scenario, which needs no router.
- `docs/ops.md`, `docs/release-flow.md`.
- CI: a script changes, so the pull request runs the full build; the ops suite runs the new tests.
