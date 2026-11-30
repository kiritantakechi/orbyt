# Tasks

## 1. The requirements within the limit (design D1 to D4)

- [x] 1.1 The deltas of the 19 specs: 21 requirements removed and their 49 parts added, 7 modified, 3 added beside the ones they were divided from.

  Verify: `openspec validate spec-strict --strict` passes. Seen 2026-11-30, by a script over the specs and the deltas: every requirement text of the deltas is within 500 characters, the longest two 499; each scenario of a removed requirement is under exactly one of its parts, in the same words; the words of each requirement differ from the words of its parts only as design D4 and D5 list.

- [x] 1.2 The markers of the 93 scenarios whose requirement has a new name, in 14 test modules, and the 12 entries of `tests/verified-elsewhere.toml`.

  Verify: `just check`: spec-coverage finds a test or an entry for every scenario, of the specs and of this change, and no marker without a scenario.

## 2. The three divided requirements (D5)

- [x] 2.1 firmware/rootfs: `test_boot_chain` in two, the kernel FITs' part as the test of "Inspect the slots' kernel FITs".

  Verify: both tests pass on a built image. Seen 2026-11-30 on the factory image of the R4S's dev build of e3fc44a, without the emulator: the new test passes on both slots' kernel FITs, and `test_boot_chain` passes its loader's, its U-Boot FIT's and its environment's asserts and stops at the read of `u-boot.config`, which the build as it was kept does not hold.

- [x] 2.2 testing/emulation: `tests/unit/test_prepare.py` names the SD host controller and the options QEMU must not get; the entry for "The machine given to QEMU". quality/undefined-behavior: the entry for "A warning of another option", which `tests/unit/test_warnings.py` asserts.

  Verify: both unit test modules pass, for both boards' machines.

## 3. The archive

- [x] 3.1 Archive, and move each spec's added requirements to where the requirement they replace or were divided from stood.

  Verify: `openspec validate --all --strict` passes all 39 specs; `just check` passes, spec-coverage with 431 scenarios covered, 40 verified elsewhere and none missing; each spec holds the requirements and scenarios the archive wrote, in another order only.

## Workflow follow-up

- The suites run on the emulator in the build workflow's run of this change's pull request, on both boards, as its release verification; the run is recorded for this change in docs/ci.md.
- Archived with stack-hygiene, before that run.
