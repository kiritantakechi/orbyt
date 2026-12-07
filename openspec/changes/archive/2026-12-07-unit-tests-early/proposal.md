# Proposal

## Why

`tests/unit` runs only in CI's `system-test` job, in the `system` suite of each board, after the firmware build: one to five hours after a push. 176 of its 250 tests need nothing a build makes; in the quality devShell they pass in about 10 seconds. A change to the harness or to a script hears of a broken unit test hours later, or a day later when the build fails for another reason first.

Run outside `just test`, as `pytest unit`, the other 74 end in `KeyError: 'ORBYT_EMU_DIR'`, `FileNotFoundError` or a script that cannot find `orbyt-build-fhs`, none of which says how the test is run.

## What Changes

- **The unit tests that need no build in the `check` job.** A step after `just check` runs `just unit-test`, a new recipe: `tests/unit` without the tests that need a build's emulator files, the build tree or `orbyt-test-fhs`. It runs on every push and pull request, documentation-only ones included, with no build before it.
- **What a unit test needs, by its marks.** `emulation` is marked by the harness itself on every test whose fixtures read the emulator's files of a build; `test_environment` by a module that needs `orbyt-test-fhs`, its tools and a namespace's root; `build_tree` stays as it is. `just unit-test` deselects the three; `just test` still runs every test, as the system suites do.
- **A clear failure without the emulator's files.** A test of a build run outside `just test` fails at its setup, saying it runs under `just test`.
- **`docs/ci.md` and `docs/dev-setup.md`** name the step and the recipe.

## Capabilities

### New Capabilities

None.

### Modified Capabilities
- `testing/harness`: the unit tests that need no build run in the check workflow, and each other unit test is marked with what it needs.

## Impact

- `.github/workflows/check.yml`: one step in the `check` job; the job keeps its name, the check main's rules require.
- `justfile`, `scripts/unit-test.sh`: the recipe.
- `tests/orbyt_tests/model/markers.py`, `tests/orbyt_tests/model/fixtures.py`, two unit modules' marks, and the scenario's test in `tests/testing/test_harness.py`.
- About 30 seconds more in each `check` run.
