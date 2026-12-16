# Tasks

## 1. The registry (design D1, D2)

- [x] 1.1 `scripts/lib/registry.sh`, `scripts/toolchain-pull.sh`, `toolchain-held.sh`, `toolchain-push.sh`; their recipes; `oras` in the quality tools.
- [x] 1.2 `build.yml`: the host stage takes a toolchain from the registry before building it, and on main hands one the registry lacks to `toolchain-publish`, which attests and publishes it; the firmware jobs fall back to the registry.
- [x] 1.3 `docs/ci.md`: the jobs, the registry, what replaces the claim that the toolchain stays in the cache.

  Verify: with a local registry (`ORBYT_REGISTRY=localhost:5000`), push, held and pull behave as designed, an archive without the stand-in's attestation is left alone; `actionlint` passes.

## 2. Tests (design D1, D2)

- [x] 2.1 A stand-in oras; the stand-in gh answers `attestation verify`; a test per new scenario.

  Verify: `just check` passes and `tests/build/test_ci.py` passes outside the emulator.

## 3. Verification

- [x] 3.1 CI on the branch: the check job, and every suite on both boards, the host stage reading the registry without error.
- [x] 3.2 Main's first run after the merge publishes its toolchain, attested; a later run whose cache lacks it takes it from the registry.

  Verify: every job passes, the run recorded in `docs/ci.md`; the package `toolchain` holds main's key, and `gh attestation verify` accepts it.
