# Proposal

## Why

On 2026-12-13 the maintainer asked where Orbyt could still be modernized ("你觉得现在哪里还有可以现代化升级的") and chose every proposal of the survey, each in a pull request of its own ("11 项全部做"). This change is the second: the host stage's toolchain kept where the cache cannot lose it.

The toolchain archive, about 1.2 GB, lives in the repository's actions cache, whose 10 GB quota evicts the least recently used entry. A branch with toolchain inputs of its own saves another archive, and main's went within 3 to 5 hours (runs 46656243152, 46746922688 and 47559849669 built anew a key main had saved). Each loss costs a run a cold host stage of about 3 hours, before any board builds.

## What Changes

- Main's runs publish each toolchain archive the registry lacks, built or restored, in the repository's package registry as an OCI artifact, `ghcr.io/<owner>/<repository>/toolchain:<key>`, attested by the run (build provenance). A job of its own, `toolchain-publish`, alone may write to the registry; it builds nothing.
- A host stage whose actions cache lacks its key takes the archive from the registry, after verifying that main's run of the build workflow attested it, and builds the toolchain only when the registry holds none so attested. A firmware job whose cache lost the run's toolchain does the same.
- `oras` joins the quality tools; `just toolchain-pull`, `toolchain-held` and `toolchain-push` run it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: main's toolchains kept in the registry, and a lost toolchain taken from the registry (new requirements).

## Impact

- `.github/workflows/build.yml`: the host stage's and firmware jobs' registry steps, the job `toolchain-publish`.
- `scripts/lib/registry.sh`, `scripts/toolchain-pull.sh`, `toolchain-held.sh`, `toolchain-push.sh`; `justfile`; `flake.nix` (`oras`, outside the toolchain's key).
- `tests/build/test_ci.py`: a test for each scenario, with a stand-in oras (`tests/orbyt_tests/model/fake_oras.py`) and the stand-in gh's `attestation verify`.
- `docs/ci.md`: the jobs, the registry, and the claim that the toolchain stays in the cache corrected.
- CI: the build workflow changes, so the pull request runs the full build, its host stage reading the registry. The first main run after the merge publishes main's current toolchain; until then every run builds or restores as before.
