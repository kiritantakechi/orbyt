# Tasks

## 1. The lock (design D1, D3)

- [x] 1.1 Leave grpcio out; ruff 0.17.7, ty 1.4.0; the week's cooldown; ty's two name checks.

  Verify: `uv lock` removes grpcio and grpcio-reflection and records `exclude-newer-span = "P7D"`; `uv lock --check` passes; `just check` passes.

## 2. Encodings (design D2)

- [x] 2.1 Name the encoding of every text I/O of the tests; the warning in the tests' environment, the error in their modules.

  Verify: an AST scan finds no text I/O without an encoding; `just unit-test` passes; a probe test that writes text without one fails, and a probe module outside the tests that does only warns.

- [x] 2.2 A quality test for the rule.

  Verify: `test_a_default_encoding_fails_the_test` passes.

## 3. pytest and the harness (design D4, D5)

- [x] 3.1 `strict = true`; only the plugins the tests name, here and in spec-coverage's collection.

  Verify: every test collects; an unknown marker fails the collection; the harness's coverage tests collect their scratch trees (`testing/test_harness.py`).

- [x] 3.2 Constants frozen, dataclasses slotted.

  Verify: ruff, ty and tach pass; `just unit-test` passes.

## 4. Verification

- [x] 4.1 CI on the branch: every suite on both boards.

  Verify: every job passes; the run is recorded in `docs/ci.md`. Run 49031798891 on 1ef15c1.
