# Proposal

## Why

Release assets are cryptographically signed for verification on the router (`release/signing`), but `SHA256SUMS` alone does not prove to external verifiers which repository workflow built a downloaded image or package archive. Without immutable releases enabled on GitHub, a published Release's assets can also be deleted and re-uploaded even when a tag ruleset protects its tag.

GitHub artifact attestations (`actions/attest`, producing SLSA build provenance signed via Sigstore) record the exact repository, commit, and workflow run that produced each asset, verifiable with `gh attestation verify`. Enabling GitHub immutable releases locks a published Release's tag and assets permanently and emits a release-level attestation.

## What Changes

- **Attest every asset before creating the Release**: the `publish` job assembles the release (`just release-assemble`), attests the build provenance of every asset listed in `SHA256SUMS` via `actions/attest`, and then publishes the GitHub Release (`just release-publish`). The job receives `id-token: write` and `attestations: write`.
- **Split assembly from publication**: `release-publish.sh` is split into `release-assemble.sh` (local staging without `--upload`) and `release-publish.sh <release>` (publication after verifying that every asset matches `SHA256SUMS`, that `SHA256SUMS` covers every asset in `release.json`, and that the target commit and branch satisfy channel and currency checks).
- **Enforce immutable releases**: enable GitHub release immutability on the repository and verify the setting in `just github-audit` whenever the caller's token has administration read access.
- **Document external release verification**: document `gh attestation verify`, `gh release verify`, and `gh release verify-asset` in `docs/release-flow.md` and `docs/install.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release/publishing`: require SLSA build provenance attestations for all release assets prior to Release creation, and enforce immutable published Releases.

## Impact

- `scripts/release-assemble.sh`, `scripts/release-publish.sh`, `scripts/github-audit.sh`, `justfile`, `.github/workflows/build.yml` (`publish` job).
- `tests/release/publishing/test_publishing.py`, upgrade-drill and device-sync test staging via `release-assemble.sh`, `tests/unit/test_github_audit.py`.
- `docs/release-flow.md`, `docs/install.md`, `docs/ci.md`, `docs/conventions.md`.
- Repository settings: GitHub release immutability enabled by the maintainer.
- CI: modifying scripts and `.github/workflows/build.yml` triggers the full build pipeline on pull requests; `publish` runs on `main` and `bump/*` branches.
