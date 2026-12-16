# Tasks

## 1. An upgrade ends as a fresh install does (design D1, D3)

- [x] 1.1 `orbyt_tests/device/state.py`: the router's state and the differences between two states; unit tests.
- [x] 1.2 The drill keeps its repository and its settings; it makes the router again from a fresh install and compares; `GENERATED`.
- [x] 1.3 The drill's configuration: uhttpd, dnsmasq, the firewall and nlbwmon as a router in use has them, each recorded.
- [x] 1.4 `test_the_drill_passes` compares the upgraded router with the fresh install.
- [x] 1.5 `80-orbyt-data` drops block detect's mounts.
- [x] 1.6 A push given 30 minutes, its output kept when it is stopped; the drill's module in a suite of its own.

  Verify: `just check` and `just unit-test` pass; in QEMU, two resets of the 2026-12-11 release with the same settings differ only in block detect's mounts, which `80-orbyt-data` now drops, and in DHCP, which the emulator's LAN serves itself; in CI, the `drill` suite and both boards' drill jobs pass.

## 2. Every pull request drills from the latest stable release (design D2)

- [x] 2.1 The model's `candidate_output`: in the drill-base profile, the run's own build beside the base; `signed_repo` signs it.
- [x] 2.2 build.yml's drill job for pull requests; the signed builds only where signing ran.
- [x] 2.3 `scripts/drill-check.sh --pull-request`; its test.
- [x] 2.4 `docs/ci.md` and `docs/release-flow.md`.

  Verify: `pytest build/test_ci.py -k drill_check`; this change's pull request runs a drill job per board.

## 3. Every service started again (design D4)

- [x] 3.1 `test_every_service_is_started_again_when_killed`, one subtest per instance; the harness's instances with their jail; listening sockets and the bus's objects.
- [x] 3.2 packages 0044 (ksmbd-tools) and openwrt 0064 (ubox), each with its write-up in `docs/patches.md`.
- [x] 3.3 openwrt 0065: the log file goes with its mount point, stopped by a command of its own since the fourth PR run; `test_the_log_follows_the_data_disk_back`, with procd's trigger commands held.

  Verify: on the R4S image of the 2026-12-11 release in QEMU, every instance but ksmbd's server and the log file came back with its sockets and objects, and with each init script as its patch has it, those two as well, a login to the share working and the log reaching the disk after it was pulled out and plugged in again; in CI, the tests pass on both boards.

## 4. Every page of the menu in a browser (design D5)

- [x] 4.1 Playwright in `tests/pyproject.toml`, Chromium and its fonts in the test environment.
- [x] 4.2 `orbyt_tests/device/browser.py` and `test_every_page_of_the_menu_draws`.
- [x] 4.3 The theme's four rules.

  Verify: on the same image in QEMU, with the new stylesheet, all 55 pages pass at both widths; in CI, on both boards.

## 5. Every operation of the pages tested (design D6)

- [x] 5.1 `test_every_operation_of_the_pages_has_a_test`.
- [x] 5.2 The Pods' page: a Pod restarted, the declarations played again.

  Verify: the check names `pods_apply` before 5.2 and nothing after.

## 6. The tests polished (design D7)

- [x] 6.1 Every test module and the harness, to `docs/conventions.md`.

  Verify: `just check` and `just unit-test` pass; spec-coverage reports no scenario missing.

## 7. Verification

- [x] 7.1 CI on the branch: the check job, every suite and the drill on both boards.

  Verify: every job passes, the run recorded in `docs/ci.md`.
