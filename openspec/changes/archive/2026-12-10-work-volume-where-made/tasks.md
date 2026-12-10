# Tasks

## 1. The workflow

- [x] 1.1 `.github/workflows/build.yml`: `ORBYT_WORKDIR` in the env of host-toolchain, firmware, system-test and drill, `ORBYT_TESTDIR` in system-test's and drill's; none in the workflow's own.

  Verify: actionlint passes; every job that prepares its runner still has `ORBYT_WORKDIR` for `scripts/runner-prepare.sh`.

## 2. Tests

- [x] 2.1 `tests/build/test_ci.py`: a job names the work volume exactly when it prepares its runner, and the workflows name it for no job.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the build suite passes in CI, and main's next run signs.
