# Design

## Context

See proposal.md for why. The current state:
- `tests/unit` holds 250 tests. CI runs them in `build.yml`'s `system-test` matrix, in the `system` suite of each board (`build ... quality testing unit`), inside `just test`, after the firmware job.
- `check.yml`'s `check` job runs `nix develop .#quality -c just check` on every push and pull request, with no paths filter, in under a minute when uv's cache holds the tests' environment.
- In the quality devShell, without `just test`, 176 unit tests pass. 33 need the emulator's files of a build: their fixtures reach `emulation_dir`, which reads `ORBYT_EMU_DIR`, through the manifest, the board or the sandbox's network. 16 run `scripts/toolchain-key.sh`, which enters `orbyt-build-fhs`. 24 build network namespaces with the sandbox's dnsmasq and openssl. One reads the build tree and is marked `build_tree` (testing/harness "Tests that need the build tree").

## Goals / Non-Goals

**Goals:**
- Every unit test that needs no build runs on every push and pull request, minutes after it.
- What a unit test needs is stated once, by a mark, and a test that needs a build fails saying so.

**Non-Goals:**
- Running the other unit tests earlier: they need a build's outputs, the tree, or the test environment, whose patched QEMU only the build workflow builds.
- Taking the unit tests out of the system suite: `just test` still runs every test, the early ones again with the build's tools.

## Decisions

### D1. A step in the `check` job, through a recipe

`check.yml`'s `check` job runs `nix develop .#quality -c just unit-test` after `just check`. A step, not a job: the job is the check main's rules require, so the unit tests decide a merge with no change to the rules, and they reuse the job's uv cache. A recipe of its own, `unit-test` (object-verb, in the `test` group), because the unit tests are no code standard of `just check`, and so that a developer runs the same selection on any Linux host. It takes `quality_prelude` as `check.sh` does, NixOS included.

Alternatives considered:
- **A 17th check of `just check`**: `just check` is the code standards (quality/code-standards), and its checks change nothing and read no test's behaviour.
- **A job of its own**: main's rules would need a new required check, and `github-audit` with them.

### D2. Marks of what a test needs

`just unit-test` runs `pytest unit -m "not emulation and not test_environment and not build_tree"`.
- `emulation`: the harness's marker plugin marks every collected test whose fixture closure holds `emulation_dir`. Every fixture of a build's outputs depends on it, so a new test is marked by the fixtures it asks for, and no list of modules is kept.
- `test_environment`: a module that needs `orbyt-test-fhs`, its tools or a namespace's root, marked with `pytestmark`: `unit/test_toolchain_key.py` and `unit/test_netprobe.py`.
- `build_tree`: as before.

A new unit test that needs the test environment and carries no mark fails in the `check` job, the next push, and is marked then; nothing is skipped silently.

### D3. A test of a build outside `just test`

`emulation_dir` fails at setup when `ORBYT_EMU_DIR` is unset, naming `just test` and `just unit-test`, instead of a `KeyError`.

### D4. Verification

- testing/harness "Unit tests that need no build", in `tests/testing/test_harness.py`: the `check` job runs `just unit-test` after `just check`; `just unit-test`'s selection, collected, holds none of the three marks and at least one test; a unit module whose tests reach the emulator's files is collected as `emulation`.
- `just unit-test` in the quality devShell with its environment cleared (`nix develop .#quality -i`): 176 passed, 74 deselected.
- This change's check run, and its build's system suites, green.

## Risks / Trade-offs

- [A test passes in the cloud but needs a tool the runner lacks] → It fails the `check` job, and is marked `test_environment`.
- [The early tests run twice per build] → About 10 seconds in each `system` suite.
