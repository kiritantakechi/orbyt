# Proposal

## Why

The first signing on main failed (run 48556483777, attempt 2, 2026-12-10): the maintainer approved it, and release-sign stopped at once with "ORBYT_WORKDIR does not exist: /mnt/orbyt". The build workflow named the work volume for every job, but only `scripts/runner-prepare.sh` makes it, and the sign job does not prepare its runner: it runs the pinned signing tools alone. `scratch_dir` puts a script's scratch files on the work volume when `ORBYT_WORKDIR` is set, so it refused the missing directory. The publish job, which prepares nothing either, would have stopped the same way. No run had signed before; the tests run release-sign and release-publish where the work volume exists.

## What Changes

- **The work volume where it is made**: `ORBYT_WORKDIR` and `ORBYT_TESTDIR` move from the build workflow's `env` to the jobs that prepare their runner (host-toolchain, firmware, system-test, drill). sign, publish, caches and upgrade-drill name neither, and their scripts keep scratch files in the runner's `/tmp`, as the weekly bump's already do.
- A test of the workflows: a job names the work volume exactly when it prepares its runner.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: the work volume named only by the jobs that make it.

## Impact

- `.github/workflows/build.yml`.
- Tests: `tests/build/test_ci.py`.
- The first stable release comes from main's first run after this change; the run of 9b90a71 re-runs with its own workflow and cannot sign.
