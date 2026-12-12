# Proposal

## Why

A security audit of the private configuration, CI and the release chain (2026-12-11) found that what decides a release could be changed by someone other than the maintainer, or without the maintainer's approval meaning what it says:

- The Nix installer, which every job runs, the signing job included, came from a tag that its owner can move (`DeterminateSystems/nix-installer-action@v23`), with FlakeHub and diagnostics on by default; every other action was pinned by tag too, and every checkout left the workflow's token in `.git/config` for the build scripts and tests to read.
- A bump branch's run signed with that branch's own scripts, Nix and actions: the token the weekly bump pushes with could change how the next candidate is signed, and only the maintainer's approval stood in the way.
- A signed manifest named no channel and no order: a candidate published as the latest stable release, or an older signed release published again, was taken by every router.
- daeuniverse's feed, whose packages run as root in the datapath, moved weekly with the OpenWrt trees, without the review honk's sources get.
- config-push trusted any host key on first use, kept the decrypted configuration on the work volume, passed the Tailscale login server and the share users unchecked to a root shell and to `/etc/passwd`, left the Tailscale auth key on the router for good, and accepted Pod declarations in plain text; the private repository ignored files by a deny-list.

On 2026-12-12 the maintainer asked for all of it to be fixed thoroughly ("全部按最优雅彻底美观现代地修复"), with no compatibility to keep: the first stable release may be withdrawn ("允许撤回第一个稳定版，不考虑兼容性包袱").

## What Changes

- **Actions pinned to commits**: every action, GitHub's own included, by a full commit SHA with its release as a comment; Dependabot proposes their updates weekly, each release at least seven days old. Nix comes from `cachix/install-nix-action`, whose commit names the release of Nix and its installer's SHA-256.
- **No credential in a checkout**: `persist-credentials: false` on every checkout; the weekly bump's push token only in the step that pushes, through a credential helper rather than the remote's URL.
- **Main's code signs and publishes**: the sign and publish jobs check out main, whichever branch they sign; publishing reads the lock of the commit built.
- **Each build signed as a release**: every manifest is signed with its channel (stable from main, candidate from any other branch) and its sequence (the build workflow's run number). Publishing takes both from the manifests and refuses a channel that is not its branch's; the device takes a release only from a channel it follows and no older than its current one, and refuses a manifest that names no release. **BREAKING**: a router running this change refuses every release signed before it, the first stable release `r20261211-d3780d7-219` included.
- **Reviewed sources**: `upstream.lock` gains a fifth column, `weekly` or `reviewed`; the weekly bump moves only the weekly sources, and daeuniverse moves with `just upstream-bump <description> --source daeuniverse` after a review.
- **config-push**: the router's host key pinned in the private repository (`just config-trust <host>`), every connection checked against it; decrypted files in the temporary directory, never the work volume; the Tailscale login server and the share users checked for their form, and a system account refused as a share user; Tailscale's auth key removed once its login succeeded; Pods committed as `pods/*.yaml.enc`.
- **The private repository's `.gitignore` an allow-list** of what config-push reads.
- **The weekly audit** also reads back that main can be neither deleted nor rewritten and that release tags can be neither moved nor deleted.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: actions pinned to commits, Nix from a checked installer, no credential left in a checkout.
- `release/signing`: main's code signs every branch's build; each build signed as a release.
- `release/publishing`: a Release as its builds were signed; release notes from the lock of the commit built; tags and main that do not move.
- `release/device-sync`: the channel read from the signed manifest; no release older than the current one.
- `release/upstream-bump`: sources that move only after a review; the push token in its step alone.
- `ops/config-push`: the pinned host key, values checked for their form, share users of their own, the Tailscale key gone, Pods encrypted.

## Impact

- `.github/` (every workflow and local action, `dependabot.yml`), `upstream.lock`, `justfile`.
- Scripts: `release-sign.sh`, `release-publish.sh`, `lib/manifest.sh`, `upstream-bump.sh`, `lib/upstream.sh`, `bump-open.sh`, `config-push.sh`, `config-push.d/device.uc`, `config-init.d/gitignore`, `github-audit.sh`, and the new `config-trust.sh`.
- Firmware: `orbyt-sync` (`PKG_RELEASE` 7) and its manifest helper.
- The private repository: its `.gitignore`, and `known_hosts` once the maintainer pins the router's key; Pods, should there be any, encrypted.
- GitHub settings, made by the maintainer or in their browser: rules for main and the release tags, SHA pinning required once this is on main.
- Tests: `tests/build/test_ci.py`, `tests/release/` (signing, publishing, device sync, upstream bump), `tests/ops/test_config_push.py`, `tests/unit/test_github_audit.py`.
