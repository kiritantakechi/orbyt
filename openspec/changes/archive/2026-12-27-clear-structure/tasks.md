# Tasks

## 1. CI in stages and suites (design D1, D2, D3)

- [x] 1.1 `host.yml`, `firmware.yml` and `system-test.yml`; `build.yml` calls them; the actions `toolchain` and `build-caches`.
- [x] 1.2 `ubsan.yml` and `audit.yml`; `build.yml` and `check.yml` without their schedules.
- [x] 1.3 `tests/suites.toml`, `just suites`, `just suite`, the library module `suites`; the large suites split.
- [x] 1.4 `docs/ci.md`, `docs/ci-caches.md`, `docs/release-flow.md`, `docs/undefined-behavior.md`; `tests/verified-elsewhere.toml`.

  Verify: `just check actionlint zizmor`; `tests/build/ci`; `tests/unit/test_suite.py`.

## 2. The tests (design D4)

- [x] 2.1 The rule in `spec-coverage`, with its test.
- [x] 2.2 The modules of `build/boards`, `build/ci`, `network/proxy-engine`, `network/transparent-proxy`, `ops/config-push`, `release/device-sync`, `release/publishing`, `release/upstream-bump`, `services/containers`, `services/file-sharing`, `services/traffic-accounting`, `services/vpn`, `storage/data-disk` and `testing/harness` as directories; the unit tests of the shell library as `tests/unit/lib`.
- [x] 2.3 The harness: `device` (`shell`, `procd`, `modules`), `sandbox` (`topology`, `netprobe`), `services` (`backend`, `honk`, `sing_box`, `proxy`, `proxy_api`, `online`, `hooks`, `dependents`, `targets`), `model` (`workflows`, `suites`, `builds`, `publishing`, `upstreams`).

  Verify: `just check`; `just unit-test`; the tests of `tests/build` and `tests/testing` that need no build.

## 3. The scripts (design D5)

- [x] 3.1 `config-push.d/push.uc` and its modules in place of `device.uc`; `config-push.sh` in named steps.
- [x] 3.2 `check.sh`, `fmt.sh` and `pin-audit.sh` in named steps; the library module `quality`.

  Verify: `just check`; a whole configuration pushed to an emulated router, and one that fails and is put back; the suites `config-push` and `config-push-failure`.

## 4. The web interface (design D6)

- [x] 4.1 `luci-theme-corona/styles`, joined by its package; `test_shared_facts.py` holds `STYLES` to the directory.
- [x] 4.2 `luci-app-orbyt/ucode/orbyt`, the backend's modules.
- [x] 4.3 The pages in a browser again.

  Verify: the joined stylesheet against the old one; on an emulated router, each page in both themes, light and dark, at a desktop's and a phone's width; the suite `web`.

## 5. The daemons (design D7)

- [x] 5.1 `orbyt-proxy`, `orbyt-discovery` and `orbyt-terminal`; tests of mDNS's records and of the terminal server's parts.

  Verify: `cargo test`, `cargo clippy --all-targets`, `cargo doc`; the old and the new `orbyt-proxy` render the same configurations.

## 6. The flake (design D8)

- [x] 6.1 `nix/`, and `flake.nix` on it.

  Verify: every package's and shell's derivation has the path it had.

## 7. The conventions

- [x] 7.1 `docs/conventions.md`: how a file is split, and where the parts go.

  Verify: `just check`.

## 8. Verification

- [x] 8.1 CI on the branch: every suite passes on both boards, with the host stage built anew.

  Seen: build 51483322192 on d81f6ac (2026-12-24), every suite and both drills, each job on its first attempt. The host stage was built anew in build 51415604595 on 2fb54aa (2026-12-23), whose toolchain it took.
