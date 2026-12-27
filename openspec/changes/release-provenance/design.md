# Design

## Context

- The `publish` job in `.github/workflows/build.yml` runs `main`'s tooling after every board passes the upgrade drill. Previously, a single script assembled the release directory and invoked `gh release create` in one step.
- `actions/attest` v4 generates SLSA build provenance predicates signed via Sigstore for subjects specified by path, digest, or a checksums file. It requires `id-token: write` (to obtain the workflow OIDC certificate) and `attestations: write` (to store attestations on GitHub and in Sigstore's public transparency log).
- GitHub immutable releases permanently lock a published Release's tag and assets upon publication and attach a GitHub release attestation. Draft releases remain mutable while assets upload (`gh release create` stages a draft, uploads assets, and publishes atomically). Deleting an immutable Release permanently retires its tag name, matching the repository's `r*` tag ruleset. Querying `GET repos/{repo}/immutable-releases` requires repository administration read access.

## Decisions

### D1. Attest release assets between assembly and publication

The `publish` job runs `just release-assemble`, invokes `actions/attest` with `subject-checksums` pointing at the staged `SHA256SUMS`, and only then runs `just release-publish`. No GitHub Release can exist without asset provenance: if attestation fails, nothing is published, and re-running the job reassembles and attests cleanly. Attesting via `SHA256SUMS` restricts subjects to the exact published files (`release.json` is internal staging metadata and is not attested or uploaded). The SLSA provenance predicate records the publishing workflow run on `main`, while the Release tag identifies the built source commit.

Alternatives considered: attesting after `gh release create` could leave an immutable published Release without provenance if attestation failed; using `subject-path` globs would inadvertently attest internal staging files such as `release.json`.

### D2. Separate `release-assemble` and `release-publish` scripts

`release-assemble.sh <signed> <release> [--boards] [--lock]` stages all per-board assets, `SHA256SUMS`, and `release.json` into `<release>` without uploading. `release-publish.sh <release>` validates `SHA256SUMS` with `sha256sum --check --strict`, verifies that the asset list in `release.json` matches `SHA256SUMS` one-to-one (plus `SHA256SUMS` itself), re-verifies commit currency and channel authorization from the signed manifests, and publishes the Release. This guarantees that only attested bytes can be uploaded.

Alternative considered: keeping `--upload` on a single script would either require deterministic re-assembly across steps or risk tag-date skew across UTC midnight.

### D3. Audit release immutability when token permissions allow

Release immutability is enabled in GitHub repository settings (Settings → General → Releases). `scripts/github-audit.sh` queries `repos/{repo}/immutable-releases`: an enabled response passes, a disabled response fails, and an HTTP 403/404 from an unprivileged workflow token is reported explicitly without failing the weekly scheduled audit.

## Risks / Trade-offs

- A Release published in error cannot be edited in place; withdrawing it requires deleting the Release and publishing a newer sequence number (`docs/release-flow.md`), which matches the existing `r*` tag immutability policy.
- Sigstore transparency log entries for public repositories are world-readable, exposing only build metadata already public in GitHub Actions logs.
