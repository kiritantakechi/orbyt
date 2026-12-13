# Design

## Context

- The publish job (build.yml) runs main's code after every board's drill: `just release-publish <signed> <release> --lock built/upstream.lock --upload` assembled the release and created it with `gh release create` in one step.
- `actions/attest` v4 makes SLSA build provenance by default, for subjects given by path, by digest or by a checksums file, and needs `id-token: write` (Sigstore's certificate for the run) and `attestations: write` (GitHub's store). The public repository's attestations go to Sigstore's public transparency log.
- GitHub's immutable releases (generally available since 2025-10-28) are a repository setting: from then on a published Release's assets and tag cannot change, and GitHub attests the Release. Drafts stay mutable: `gh release create` with assets creates a draft, uploads, then publishes. A deleted immutable Release leaves its tag name unusable, which the tag ruleset already does for `r*`. Reading the setting (`GET repos/{repo}/immutable-releases`) needs administration access.

## Decisions

### D1. The assets are attested between assembling and publishing

The publish job runs `just release-assemble`, then `actions/attest` with `subject-checksums` of the release's `SHA256SUMS`, then `just release-publish`. So no Release exists without its assets' provenance: when the attestation fails, nothing is published, and a re-run assembles and attests anew. The subjects are exactly the files `SHA256SUMS` lists, the ones a user checks with it; `SHA256SUMS` itself is published beside them and verified through them. The action's default predicate, SLSA build provenance, names the workflow, the run and the commit of main's code that published; the Release's tag names the commit built.

Alternatives: attesting after `gh release create` leaves a Release without provenance when the attestation fails, and an immutable one cannot be published again; `subject-path` with a glob would attest `release.json`, which is not published.

### D2. Assembling and publishing are two scripts

`release-assemble.sh <signed> <release> [--boards] [--lock]` is the former `release-publish.sh` without `--upload`, unchanged otherwise. `release-publish.sh <release>` publishes what was assembled: tag, notes and assets from `release.json`, the commit and channel from the boards' signed manifests in the release, the commit's and branch's checks as before (release-integrity D1, release-freshness D2). It first checks the assets against `SHA256SUMS` (`sha256sum --check --strict`) and that `release.json`'s assets are exactly what `SHA256SUMS` lists, with `SHA256SUMS` and `release.json` beside them, so it publishes nothing that was not attested.

Alternative: keeping one script with `--upload` taking an existing release would need the assembly to be reproducible to compare against, and a tag that names the day could change between the two steps.

### D3. Immutable releases, read back where the token can

Release immutability is set on the repository (Settings, General, Releases). `scripts/github-audit.sh` reads `repos/{repo}/immutable-releases`: enabled passes, disabled fails; when the token cannot read it, as the weekly check's cannot, the audit notes it, as it does for the bump's secret.

## Risks / Trade-offs

- A Release published by mistake can no longer be changed, only deleted, and its tag name is gone: the same as the tag ruleset already makes it, and withdrawing stays deleting the Release (docs/release-flow.md).
- The attestations are public, in Sigstore's log: the repository is public, and they hold what its runs already show.
