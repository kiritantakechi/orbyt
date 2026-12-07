# Tasks

## 1. Marks and the recipe (design D1, D2, D3)

- [x] 1.1 Register `emulation` and `test_environment` in the marker plugin, and mark `emulation` by the fixture closure (D2); mark `unit/test_toolchain_key.py` and `unit/test_netprobe.py` `test_environment`.

  Verify: `pytest unit -m "not emulation and not test_environment and not build_tree"` in the quality devShell: 176 passed, 74 deselected.
- [x] 1.2 `emulation_dir` fails at setup without `ORBYT_EMU_DIR`, naming both recipes (D3).

  Verify: `pytest unit/test_keys.py` in the quality devShell fails at setup with that text.
- [x] 1.3 `scripts/unit-test.sh` and the `unit-test` recipe; the `check` job's step (D1); `docs/ci.md` and `docs/dev-setup.md`.

  Verify: `just check` passes, its `skeleton` check included; `just unit-test` passes in `nix develop .#quality -i`.
- [x] 1.4 The scenario's test in `tests/testing/test_harness.py` (D4).

  Verify: `spec-coverage` reports the scenario covered.

## 2. Integration (design D4)

- [x] 2.1 A green `check` run with the step, and a green build whose `system` suites run the scenario's test.

  Verified: check run 47870119836 (its "Unit tests" step passed) and build run 47870120005 on b7c1c26, every job green; both boards' `system` suites passed `tests/testing/test_harness.py`.

## Workflow follow-up

- Archive the change once it is green, then merge it, and bring main to Codeberg.
