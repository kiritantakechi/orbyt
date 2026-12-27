# Tasks

## 1. Two-step assembly, attestation, and publication (design D1, D2)

- [x] 1.1 Split local staging into `scripts/release-assemble.sh` (removing `--upload`) and expose `just release-assemble`.
- [x] 1.2 Add `scripts/release-publish.sh <release>` verifying `SHA256SUMS` coverage and digests before running branch/commit checks and `gh release create`; expose `just release-publish`.
- [x] 1.3 Update the `publish` job in `.github/workflows/build.yml` to assemble, run `actions/attest` with `subject-checksums`, and publish with `id-token: write` and `attestations: write`.
- [x] 1.4 Update `tests/release/publishing/test_publishing.py` and release staging callers to cover two-step assembly and publication and all provenance scenarios.
- [x] 1.5 Document release attestation and verification commands in `docs/release-flow.md`, `docs/install.md`, and `docs/ci.md`.

  Verify: `just check` and `just unit-test` pass; `pytest release/publishing/test_publishing.py` passes locally without a firmware build.

## 2. Immutable releases (design D3)

- [x] 2.1 Check `repos/{repo}/immutable-releases` in `scripts/github-audit.sh` and cover enabled, disabled, and unprivileged-token responses in `tests/unit/test_github_audit.py`.
- [x] 2.2 Document enabling repository release immutability in `docs/release-flow.md`.
- [x] 2.3 Enable release immutability in the GitHub repository settings.

  Verify: `just github-audit` with the maintainer's token confirms release immutability is enabled.

## 3. Verification

- [x] 3.1 Pass CI on the branch across `check` and every system-test suite on both boards.
- [ ] 3.2 Verify that the first Release published after merging carries valid SLSA provenance attestations.

  Verify: every CI job passes, and `gh attestation verify` succeeds against the published release assets.
