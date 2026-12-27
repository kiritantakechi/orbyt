# Proposal

## Why

The maintainer asked on 2026-12-23 for one more round over the whole repository: "现在我们进行大规模重构清理整理吧，以顶级工程师标准，代码现代美观通用对称。让代码像第一次写出来的一样整齐。" (a large refactoring and cleanup, to the standard of a top engineer: modern, beautiful, general and symmetric code, as tidy as if written that way the first time), "包括拆分ci" (including splitting up the CI).

first-release-baseline removed what served earlier builds and shared-parts gave each shared part one place. What was left is size: files that had taken in one topic after another until none of them said what it is about. `build.yml` held the whole pipeline in 839 lines, with the list of the test suites inside a job's matrix; the theme's stylesheet was one file of 3572 lines; test modules ran to 1218 lines, and the harness's to 1260; `device.uc`, `flake.nix`, `luci.orbyt` and the Rust daemons' largest modules each did several jobs. A reader looking for one thing had to know where in such a file it was, and parts that do the same for two backends or two protocols were laid out differently because each had grown by itself.

## What Changes

- **CI is split.** The host stage, the firmware stage and the system tests are workflows of their own, which `build.yml` and the weekly UBSan run call; that run and the weekly audit are workflows of their own too. The checks `check` and `upgrade-drill`, which main's rules require, keep their names.
- **The suites are data.** `tests/suites.toml` lists the system tests' suites, `just suite <board> <profile> <suite>` runs one as CI does, and the large ones are split, so that a run waits less for its slowest job.
- **A capability's tests may be a directory**, one module for each topic, where one module had grown too large; the harness's own large modules are split in the same way.
- **The router's side of config-push** is a program and its modules, one for each kind of service.
- **The theme's stylesheet** is written in parts, which the package joins into the one file the browser loads, and the backend of Orbyt's own pages has a module for each page.
- **The Rust daemons** lay out like parts alike: both proxy backends, both discovery protocols, and every format with a reader and a writer.
- **The flake** says which shells and packages there are; what is in them is in `nix/`.

What a router does and keeps stays as it is.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: the weekly UBSan run as a workflow of its own, the suites written once, the variables of every workflow named for the project.
- `release/upstream-bump`: the drill of a pull request as one of its system tests' suites.
- `testing/harness`: where a scenario's test lives.

## Impact

- `.github/workflows/`: `build.yml`, `check.yml`; new `host.yml`, `firmware.yml`, `system-test.yml`, `ubsan.yml`, `audit.yml`; `.github/actions/`: new `toolchain` and `build-caches`.
- `scripts/`: new `suite`, `suites` and the library modules `suites` and `quality`; `config-push.sh` and `config-push.d/`; `check`, `fmt`, `pin-audit`, `drill-check`.
- `tests/`: `suites.toml`, new; the modules of eleven capabilities, the unit tests of the shell library and the harness (`orbyt_tests`) in smaller modules.
- `feed/luci/luci-theme-corona`, `luci-app-orbyt`; `luci-app-tailscale` and `luci-lib-page` in a few lines.
- `crates/orbyt-proxy`, `orbyt-discovery`, `orbyt-terminal`; `feed/utils/orbyt-daemons` moves up a release.
- `flake.nix`, `nix/`.
- `docs/ci.md`, `docs/ci-caches.md` (new), `docs/conventions.md` and the documents that name a file that moved.
- The toolchain's key moves, as `core.sh` and `toolchain.sh` do, so CI builds the host stage anew, once on the branch and once on `main`.
