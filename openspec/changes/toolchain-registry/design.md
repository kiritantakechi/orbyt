# Design

## Context

- The host stage packs the tools and every toolchain into one archive, `toolchain-cache.tar.zst`, about 1.2 GB, keyed by `just toolchain-key`. The firmware jobs restore it from the actions cache, which a run on any branch can read from main but not the reverse, within a 10 GB quota shared by every ref.
- The repository is public. GitHub's package registry stores public packages without charge, and a package that a workflow creates with its token takes the repository's visibility and permissions.
- Release provenance (release-provenance, a pull request of its own) attests the release with `actions/attest` at v4.2.2; this change pins the same.

## Decisions

### D1. Main's runs publish, from a job of its own

On main's pushes, the host stage asks the registry for its key (`oras manifest fetch`). When the registry lacks it, whether the stage built the archive or restored it from the cache, it uploads the archive as a one-day workflow artifact, and `toolchain-publish` attests it (`actions/attest`, build provenance with the archive as subject) and pushes it with `oras` under the key, its manifest annotated with the repository as source. That job alone has `packages: write`, with `id-token: write` and `attestations: write` for the attestation; it prepares no runner, checks out without credentials and runs one recipe. The host stage, which builds third-party code, keeps read access alone.

A branch's or pull request's toolchain is never published: it stays in its own actions cache, as before.

Tags are not pruned. A key is a hash of the toolchain's inputs, so an old tag is never asked for again, and a public package's storage is free.

Alternatives: pushing from the host stage would give `packages: write` to the job that compiles upstream code. Restoring the archive in a separate job from the actions cache does not work: a cache entry's version includes its path, the work volume, which only a prepared runner has (build/ci "The work volume only where a job makes it").

### D2. An archive counts only with main's attestation

A host stage whose cache lacks its key pulls the archive without a login and runs `gh attestation verify` on it, requiring the build workflow as signer, `refs/heads/main` as its ref and a GitHub-hosted runner. Only then does it use the archive and skip the build; it saves it to the actions cache for the run's firmware jobs. An archive without that attestation is left alone, with a warning annotation, and the stage builds the toolchain: whoever wrote it, it never reaches a build. A registry that cannot be reached counts as one without the archive.

A firmware job restores the toolchain from the cache as before; should the cache have lost it since the host stage, as for a re-run days later, it pulls it the same way, and fails at unpacking when the registry has none.

The attestation shows where an archive came from, not that what built it was sound. A compromise of main's build is handled as one of its caches is: delete the versions that run published (docs/ci.md).

## Risks / Trade-offs

- The registry or Sigstore unreachable: the run builds, as it did before this change.
- A version deleted by hand: the next run builds that key, and main's next run publishes it again.
