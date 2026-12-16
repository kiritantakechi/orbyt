# Proposal

## Why

The `ubsan` profile instruments every target package with UBSan in trap mode, so undefined behavior that the system tests make the code run kills its process and fails a test (quality/undefined-behavior). It has run by hand only: its last runs were on 2026-10-10, and the services added since (Podman, Tailscale, Cloudflare Tunnel, the data disk's tools, the BBRv3 module's user space) have never run under it. The test-coverage assessment of 2026-12-13 ranked this fourth, and the maintainer asked for general tests that cover a whole class; a weekly run in CI makes UBSan one.

## What Changes

- **The ubsan profile on ci**: the profile becomes the ci profile with the UBSan seed after it, so it tests what CI tests and ships, and its toolchain is ci's, under ci's key: a CI run of it takes main's toolchain from the cache or the registry.
- **A weekly run**: `build.yml` runs every Saturday at 18:00 UTC on main with the `ubsan` profile, and a run started by hand can name the profile. The run builds every board and puts each through every system test suite, as a ci run does.
- **Nothing kept from it**: a ubsan run saves no compiler cache and prunes none, audits no image, and signs, drills and publishes nothing. Its concurrency group names the profile, so the weekly run and a push to main run apart, and its drill check takes a name of its own, so it never stands for the check main's rules require.
- **A trap names its function**: a ubsan image keeps its symbols, and a trap's report adds the function, read from the image's own file, since a CI run has no build tree beside its tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: a weekly build under UBSan; the build workflow's variables named for the project (new requirements).
- `quality/undefined-behavior`: a trap names the function it trapped in, and a ubsan build keeps its symbols (modified requirement).

## Impact

- `config/profiles`, `config/ubsan.seed`: the ubsan profile on ci. A local `just build <board> ubsan` now builds every kmod and no signing key, as ci does.
- `.github/workflows/build.yml`: the schedule, the `profile` input, `ORBYT_PROFILE` in every step that names a profile, the guards, the drill check's name in a ubsan run.
- `tests/build/test_ci.py`, `tests/release/test_upstream_bump.py`, `tests/unit/test_lib.py`; the trap reports (`tests/orbyt_tests/device/ubsan.py`, `tests/orbyt_tests/model/elf.py`) and their unit tests.
- `docs/ci.md`, `docs/undefined-behavior.md`.
- `patches/packages/0047`: db's libtool passes every sanitizer option, the first package of the ci profile's that a ubsan build stopped at; `patches/openwrt/0021`: the libtool check reads the libtools a configure made, so db's unused copies stop nothing; `docs/patches.md`. 0021 is in `include/`: the toolchain key moves, and the next runs build the toolchain cold once. `patches/openwrt/0067`: ucode writes an empty vector without a null pointer, which the first run's `ucode -c` of LuCI's templates trapped on. `patches/openwrt/0071`: ncurses reads 32-bit numbers without a signed shift overflow, which zsh trapped on at each login of the web terminal.
- CI: a full build of both boards and their system tests once a week, about the cost of a main run, on the free runners of a public repository.
