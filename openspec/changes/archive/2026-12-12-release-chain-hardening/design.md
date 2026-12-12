# Design

## Context

- The build workflow signs on main and on `bump/*` once the maintainer approves the `release-signing` environment, which holds the release keys (r4s-release-pipeline D1, D7). The weekly bump pushes `bump/<date>` and opens its pull request with `BUMP_PUSH_TOKEN`, a fine-grained token of the maintainer's (bump-branch-runs D4).
- `orbyt-sync` takes the newest Release of its channel from GitHub, verifies the manifest with usign against the keyring in the image, and makes a release current only when every file matches (device-sync). Which Release is newest, and whether it is a prerelease, is what GitHub says.
- config-push decrypts the private repository with sops into a scratch directory, uploads it over SSH as root and applies it with `device.uc` (config-push).
- Nothing here needs compatibility: the maintainer allowed the first stable release to be withdrawn (2026-12-12).

## Goals / Non-Goals

**Goals:**
- Only commits the maintainer reviewed decide what runs in CI, what signs, and what a router installs.
- A credential reaches only the step that uses it.
- A router takes no release older than its own, nor a candidate on the stable channel, whatever the Releases page says.

**Non-Goals:**
- Settings outside this repository (Cloudflare's token scopes, Codeberg's tokens): `docs/ops.md` and `docs/release-flow.md` say what to set.
- A second signature or a transparency log: the release keys stay the root of trust.

## Decisions

### D1. Actions pinned to commits; Nix from a checked installer

Every `uses:` outside the repository names a 40-hex commit and, as a comment, the release it is (`# v7.0.1`); `tests/build/test_ci.py` refuses any other form. Dependabot proposes updates weekly for the workflows and every local action (`directories: [/, /.github/actions/*]`), grouped, each release at least seven days old (`cooldown`), so a compromised release has a week to be found before it is proposed.

Nix comes from `cachix/install-nix-action`, pinned the same way: its commit names the release of Nix and the SHA-256 of that release's installer, which it checks before running it, and it sends nothing anywhere. KVM stays off, as the emulator runs aarch64 under TCG. Alternatives considered: `DeterminateSystems/nix-installer-action` pinned by SHA with `determinate: false` and its diagnostics off (its installer is a binary fetched from Determinate's site by tag, and the defaults change with its releases); a hand-written install step (a second copy of what the action does, to keep current by hand).

### D2. Main's code signs and publishes

The sign and publish jobs check out main: the commit built when that is main's, `refs/heads/main` otherwise. One YAML anchor (`&main-code`) holds that checkout for both. Publishing takes `upstream.lock` from the commit built, in a sparse checkout of that file alone, and passes it with `--lock`, so a bump's notes name the lock it moved. A branch's own `scripts/`, `flake.nix` and `.github/` therefore never run with the release keys or with `contents: write`; only its unsigned artifacts and its lock reach those jobs, and signing verifies the artifacts against their manifests before it signs (signing). Alternative considered: dropping `bump/*` from the environment's branches (no candidate, and no drill of an upgrade before a bump merges).

### D3. No credential in a checkout; the push token in one step

Every checkout sets `persist-credentials: false`. The weekly bump checks out with the workflow's read-only token, and `BUMP_PUSH_TOKEN` is in the environment of the step that pushes and opens the pull request alone. `bump-open.sh` gives it to git through a credential helper for its own `ls-remote` and `push` (`git -c credential.helper=…`), so it is in no URL, no remote and no file; `gh` reads it from `GH_TOKEN`.

### D4. Sources that move after a review

`upstream.lock` names, in a fifth column, how each source moves: `weekly` (openwrt, packages, luci) or `reviewed` (daeuniverse, whose packages run as root in the datapath, and which no one else reviews). `upstream-bump` moves the weekly sources; with `--source <name>` it moves that one source alone, whatever its column, which the maintainer runs once its changes are reviewed, as honk's are (`docs/supply-chain/honk.md`). A column neither value names stops the bump.

### D5. Each build signed as a release

`release-sign.sh` requires `--channel stable|candidate` and `--sequence <n>`, and signs them into every manifest as `"release": {"channel", "sequence"}`, under the same usign signature as the files. The build workflow passes `stable` on main and `candidate` elsewhere, and its run number (`GITHUB_RUN_NUMBER`), which grows with every run of the workflow on any branch, so a candidate and the stable release built after it are ordered.

`release-publish.sh` reads both from the manifests: every board's must be the same, and on an upload the branch must match the channel (main publishes stable releases, every other branch candidates). The tag ends with the sequence; `--prerelease` and `--run` are gone, as the manifest says both.

`orbyt-sync` admits a verified manifest only when its channel is one the router follows (stable takes stable; candidate takes both) and its sequence is no lower than the current release's; a manifest without a release is refused. A current release without one sets no floor, so a router that runs this change for the first time takes the next release. An equal sequence is taken: the same build published under another tag is the same release. A release kept on the data disk is admitted the same way before it is made current again. Alternatives considered: the Release's tag or date as the order (not signed, so anyone who may edit Releases could set them); a counter kept on the router alone (lost with the data disk, and still unsigned).

The first stable release, `r20261211-d3780d7-219`, names no release, so a router running this change refuses it; a router running it takes the next stable release, as its current release sets no floor. Withdrawing it rolls back no router.

### D6. config-push: a pinned router, checked values, nothing left behind

- **The host key**: `just config-trust <host>` scans the router's Ed25519 key and writes it to the private repository's `known_hosts` under the alias `router`, printing its fingerprint to compare with the router's own (`docs/ops.md`). Every `ssh` and `scp` of a push uses that file alone (`StrictHostKeyChecking=yes`, `HostKeyAlias=router`, no global file, no key updates); without it the push stops before it connects. One alias, so the router's address may change and the key may not.
- **No work volume**: the push unsets `ORBYT_WORKDIR`, so its scratch directory, which holds the decrypted configuration, is in `TMPDIR`.
- **Values in their form**: before anything reaches the router, jq checks that Tailscale's login server is an `https` URL of letters, digits and `.:/_~-`, that each share user's name is a system user name (`[a-z_][a-z0-9_-]{0,31}`), and that each password is a non-empty line. `device.uc` refuses a share user whose name is an account or a group with another ID than the shares' (1000), such as `network`, so a push never rewrites a service's account.
- **The Tailscale key**: removed once its login succeeded; a later push writes it again only when it changes Tailscale's configuration, and logs in with it.
- **Pods encrypted**: `pods/<name>.yaml.enc`, encrypted with `sops encrypt` as a binary file, decrypted into the upload; a plain `pods/*.yaml` stops the push. A Pod's declaration holds its environment, often a secret.

### D7. The private repository ignores everything it does not read

`config-init` writes a `.gitignore` that ignores every path but those config-push reads (`.sops.yaml`, `known_hosts`, `secrets/*.enc.yaml`, `honk/*.dae.enc`, `uci/*.uci.tmpl`, `pods/*.yaml.enc`, `pods/*.options`), so a decrypted file, an editor's backup or a stray export is never added by `git add -A`.

### D8. Main and the release tags do not move

main's ruleset also forbids deleting main and pushing to it other than fast-forward, and the maintainer bypasses it for pull requests alone; a tag ruleset forbids moving or deleting `r*` tags, with no bypass. Withdrawing a release deletes the Release and keeps its tag. `github-audit.sh` reads back main's rules and the tag ruleset weekly, as it does the environment's reviewers, and now also that no administrator may bypass the environment's approval; what a workflow's token cannot read (bypass lists, the Actions settings) is the maintainer's to check, listed in `docs/release-flow.md`.
