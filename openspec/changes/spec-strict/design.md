# Design

## Context

- OpenSpec's validation measures a requirement's text, from its header to its first scenario, against 500 characters. Over that it warns, in a spec and in a change's added requirement, and in a modified requirement whose text grew past the limit; `--strict` fails on a warning.
- 28 requirements of 19 specs are over: from 501 characters (firmware/boot-rollback's "The system writes the environment where the bootloader reads it") to 1,296.
- A delta's MODIFIED requirement replaces the whole block, and validation and archive refuse one that omits a scenario the spec still has. So a scenario leaves a requirement only when the requirement is removed, and a requirement cannot be in a delta's REMOVED and ADDED sections at once: the parts of a split all take new names. tooling-hygiene replaced "Validate before pushing" this way.
- Each scenario has one test, which names it by capability, requirement and scenario (`@spec`), or an entry in `tests/verified-elsewhere.toml` that does.
- Archive appends a delta's added requirements at the end of the spec.

## Goals / Non-Goals

**Goals:**
- `openspec validate --all --strict` passes.
- A requirement states one behavior; its scenarios are that behavior's.

**Non-Goals:**
- What the specs require: no obligation is added, dropped or changed.
- The scenarios: none of the 28 requirements' scenarios changes its name, and two change their words, to take a note on how they are verified (D3).
- The requirements within the limit, however many scenarios they have.
- A check in `just check`: OpenSpec's CLI is not among the environment's tools. `openspec validate <change> --strict` warns of a new or a grown requirement before the change is archived.

## Decisions

### D1. One behavior to a requirement, within the limit

A requirement's text stays within what strict validation takes, 500 characters, by stating one behavior. A requirement over the limit that states several is split where its scenarios divide: each part takes the sentences of one behavior and the scenarios that verify it, in their words. The 21 split requirements become 49.

### D2. Replaced whole, under new names

A split requirement is removed, with its reason and where its text went, and its parts are added; none of them keeps its name, as the delta format has it. The markers of its scenarios' tests, and the entries of `verified-elsewhere.toml`, take the part's name: 93 scenarios. After the archive the parts are moved to where the requirement stood in its spec, so that a spec still reads in its order.

### D3. Tightened in place

Four requirements hold one behavior and are a few words over, and keep their name and scenarios with fewer words: "Same slot logic on the device and in the emulator", "The system writes the environment where the bootloader reads it", "Ingress shaping when configured", and "Drivers for the board's ports", whose last sentence says how the emulator can verify it and moves into the scenario's condition. "Complete boot chain" has such a sentence too, which moves the same way.

### D4. Every change of words

Beside the division of the sentences among the parts, the words change in these places only:

- build/boards: "these facts" is "the facts that differ between boards", their list being in the other part. "A build MUST refuse a toolchain that was built with a board's CPU flags" stands with the toolchain's rebuild.
- build/ci: the host stage's key lists its sources in one requirement and its target, configuration, environment and scripts in another, which begins "Beside the sources it builds". The manifest's "marked as changed when…" is a sentence of its own, "the board's OpenWrt device" is "its OpenWrt device" and "a single unit" is "one unit".
- build/upstream-pinning: the sentence on which patches are covered is shorter, and names the same four kinds.
- firmware/boot-rollback: "Every such reboot during a trial boot SHALL count toward rollback" is said in both parts. In "Same slot logic on the device and in the emulator", "the emulator's bootloader" is "the emulator's", "the same U-Boot source, and carry" is "one U-Boot source, with", and its last two sentences are one, whose "the boot disk's controller" is "that disk's controller". "the size and the offset" is "the size and offset".
- firmware/health-check: "The time limits" is "The health check's time limits".
- network/qos: "the device name of the interface" is "the interface's device name", and "that device name's length" is "that name's length".
- ops/config-push: "Every reloaded service checked" ends "One that has not SHALL be handled as a service that failed to reload", which the single text said by its place after the rollback.
- release/signing, release/upstream-bump: "It" is "The signing job" and "The bot". The drill's steps begin "For every board, the upgrade drill SHALL:", and the required check "runs the drill in the emulator, for every board".
- testing/emulation: the list of three items is one sentence.
- quality/undefined-behavior: "The UB-indicative options are…" is "The warnings that count as UB-indicative SHALL be those of these options, and of no other".

### D5. Three requirements divided, each with a scenario more

Three requirements hold two behaviors, cannot be tightened under the limit without dropping words that matter, and have too few scenarios to split:

- firmware/rootfs "Complete boot chain" keeps the loader and the U-Boot FIT. "The board's device tree in each slot's kernel FIT" takes the sentence on the kernel FIT and the third item of the scenario, as "Inspect the slots' kernel FITs"; the test's last part becomes that scenario's test.
- testing/emulation "Boot the shipped artifacts" keeps the boot through the bootloader. "The image as the board's boot disk" takes the kind of disk and that QEMU is given no kernel or command line; its scenario, "The machine given to QEMU", is what `tests/unit/test_prepare.py` asserts of each board's machine, which now also names the SD host controller and the options QEMU must not get.
- quality/undefined-behavior "UB-indicative warnings fixed or reviewed" keeps the review. "The UB-indicative options" takes the list; its scenario, "A warning of another option", is what `tests/unit/test_warnings.py` asserts of a log with a style warning and an error beside a UB-indicative warning.

## Risks / Trade-offs

- A requirement's name is how a test finds its scenario: a missed marker would leave a scenario without its test. spec-coverage fails on a marker that names no scenario and on a scenario with no test, in this change and after its archive.
- The split is by reading. A script compared each scenario before and after, and each requirement's words before with its parts' words after; D4 is the list of differences it left.
