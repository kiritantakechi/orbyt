# Tasks

## 1. Build (design D1–D4)

- [x] 1.1 Packages patch 0039: Rust target links take the `-z` options of `TARGET_LDFLAGS` (backport of openwrt 32f1c26eb631's `RUSTC_TARGET_LINK_ARGS`).
- [x] 1.2 Packages patch 0040: the release profile's opt-level and `-Ctarget-cpu`, with the feature modifiers, from `TARGET_CFLAGS`.
- [x] 1.3 Packages patch 0041: `GOARM64` from the cores of the last `-mcpu`.
- [x] 1.4 Openwrt patch 0060: `CONFIG_USE_NO_SEMANTIC_INTERPOSITION` and the `semantic-interposition` build flag; `config/toolchain.seed` sets it.

  Verify: each series applies with `git am` on its pinned tree; the variables of 0040 and 0041 evaluate as D1 and D4 say for both boards' flags, `generic`, `+nocrypto`, `-Ofast`, `-Og` and flags without `-O`.

## 2. Records and tests (design D5)

- [x] 2.1 `scripts/build.sh`: `package_cflags`, `rust_opt_level`, `rustflags` and `goarm64` in the manifest; optional fields of `Manifest`; the fixture.
- [x] 2.2 `orbyt_tests.model.elf`: the dynamic entries, `needed` (from `orbyt_tests.sandbox.oci`) and `relocations`; `tests/unit/test_elf.py`.
- [x] 2.3 `tests/firmware/test_toolchain.py`: one test per scenario.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the relocation test, run on the image of main, names the five Rust programs alone besides libstdc++.

## 3. Measured (design D6, risks)

- [x] 3.1 Build the R4S's dev profile with and without the change and record the sizes of the root filesystem, the images and the Rust programs in `docs/optimization.md`.
- [ ] 3.2 Every suite passes in CI on both boards.

## 4. Documents

- [x] 4.1 `docs/optimization.md`: the flags of Rust and Go packages, the interposition opt-out register, what stays out; `docs/patches.md`: the write-ups of 0040, 0041 and 0060.
