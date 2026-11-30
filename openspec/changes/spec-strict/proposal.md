# Proposal

## Why

On 2026-11-30 the maintainer asked for every spec to be checked. `openspec validate --all` passes all 39; `openspec validate --all --strict` fails 19 of them, on one warning 28 times: "Requirement text is very long (>500 characters)", which strict validation takes for an error. The longest, the health check's "Result handling by trial boot state", holds 1,296 characters and seven scenarios; the host stage's "Cache keyed on actual inputs" holds 1,282 and ten. Each of the 28 grew a sentence at a time, with the change that found the next case, and most now state several behaviors that their scenarios verify one by one. The maintainer chose to split and tighten them, over leaving them as they are.

## What Changes

- **21 requirements split** into 49, each stating one behavior with the scenarios that verify it. A split requirement is removed and its parts added under names of their own, because a modified requirement keeps every scenario it had.
- **4 requirements tightened** in place, by a few words each.
- **3 requirements divided**, each keeping its name and scenarios and giving part of its text to a new requirement with a scenario of its own: the kernel FIT's device tree apart from the boot chain (a test split in two), the emulator's boot disk apart from its boot through the bootloader, and the UB-indicative options apart from their review (both verified by unit tests there already).
- **The tests' markers** follow the requirements' new names: 93 scenarios, in 14 test modules and `tests/verified-elsewhere.toml`.
- No obligation is added or dropped, and no scenario of the 28 changes its name; design D4 lists every place where the words changed.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/boards`, `build/ci`, `build/environment`, `build/upstream-pinning`, `firmware/ab-upgrade`, `firmware/boot-rollback`, `firmware/health-check`, `ops/config-push`, `release/device-sync`, `release/publishing`, `release/signing`, `release/upstream-bump`, `services/containers`, `testing/harness`: requirements split by behavior.
- `firmware/boot-rollback`, `network/qos`: requirements tightened.
- `firmware/kernel`: the note on how the emulator verifies the drivers moves into the scenario.
- `firmware/rootfs`, `testing/emulation`, `quality/undefined-behavior`: a requirement divided, with one new scenario each.

## Impact

- The 19 specs, in this change's deltas.
- `tests/`: the `@spec` markers of 14 modules, `tests/verified-elsewhere.toml`, `tests/firmware/test_rootfs.py` (one test in two), `tests/unit/test_prepare.py` (two asserts more).
- No change to the firmware, the scripts or the workflows.
