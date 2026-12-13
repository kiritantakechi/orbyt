# Proposal

## Why

On 2026-12-13 the maintainer asked where Orbyt could still be modernized ("你觉得现在哪里还有可以现代化升级的") and chose every proposal of the survey, each in a pull request of its own ("11 项全部做"). This change is the sixth: the releases' provenance and their immutability.

A release's assets are signed for the router (release/signing), but nothing tells anyone else where an asset came from: whoever downloads an image or a repository archive can check it against `SHA256SUMS`, which sits in the same Release and proves nothing about who built it. And a published Release stays mutable: the tag ruleset keeps its tag, yet its assets can be deleted and uploaded again. The only stable release so far, `r20261211-d3780d7-219`, is mutable.

GitHub's artifact attestations (`actions/attest`, SLSA build provenance signed through Sigstore) record which workflow run, of which repository and commit, built a file; `gh attestation verify` checks them. Immutable releases lock a Release's assets and tag once it is published, and attest the Release itself.

## What Changes

- **Every asset attested before the Release exists**: the publish job assembles the release (`just release-assemble`), attests the build provenance of every asset `SHA256SUMS` lists with `actions/attest`, then publishes it (`just release-publish`). The job gains `id-token: write` and `attestations: write`.
- **Assembling and publishing are two scripts**: `release-publish.sh` becomes `release-assemble.sh`, without `--upload`; a new `release-publish.sh <release>` publishes an assembled release, with the checks of the commit and the branch it had, and publishes nothing unless every asset still matches `SHA256SUMS` and `SHA256SUMS` lists every asset: what is published is what was attested.
- **Immutable releases**: the repository's release immutability is on; `just github-audit` reads it back where its token can (the maintainer's; a workflow's token cannot, and the audit says so).
- **Verifying a release**: `docs/release-flow.md` says how (`gh attestation verify`, `gh release verify`, `gh release verify-asset`).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release/publishing`: provenance of every Release (new requirement); a published Release's assets do not change (the repository's rules).

## Impact

- `scripts/release-assemble.sh` (the former `release-publish.sh`), a new `scripts/release-publish.sh`, `scripts/github-audit.sh`, `justfile`, `.github/workflows/build.yml` (the publish job).
- `tests/release/test_publishing.py`; the drill's and the sync's tests assemble with `release-assemble.sh`; `tests/unit/test_github_audit.py`.
- `docs/release-flow.md`, `docs/ci.md`, `docs/conventions.md`.
- The repository's settings: release immutability, which the maintainer turns on.
- CI: scripts and the build workflow change, so the pull request runs the full build. The publish job runs on main and bump branches alone: the first release after the merge is the first attested.
