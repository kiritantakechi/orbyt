# Tasks

## 1. The image's defaults (design D1)

- [x] 1.1 `90-orbyt-defaults` and `keep.d/orbyt` in place of the twelve scripts and eight lists; the theme's script and `83-orbyt-proxy` without the upgrades that bring them.
- [x] 1.2 The tests of dynamic DNS, certificates, the LAN's domain and the theme without an earlier build's configuration; `test_upgrade_keeps_the_configuration` over every package the script sets.
- [x] 1.3 `docs/conventions.md`, `docs/services.md`.

  Verify: the old scripts and the new one give the same `uci show` over the packages' own configurations; `just check`; `just unit-test`.

## 2. The device's tools and the push (design D2, D3, D4)

- [x] 2.1 orbyt-ab: `81_orbyt_ab_environment`, `orbyt-ab.sh`, patch 0050; `tests/firmware/test_boot_rollback.py`, `docs/ab-layout.md`.
- [x] 2.2 orbyt-sync: the crontab's line, the manifest's stamp, no leftover directory; `tests/release/test_device_sync.py`, `docs/release-flow.md`.
- [x] 2.3 config-init and the push; `tests/ops/test_config_push.py`, `docs/ops.md`.

  Verify: the preinit step under busybox's ash with each state of the file and the command line; config-init's tests, which need no build.

## 3. The lock (design D5)

- [x] 3.1 `upstream.lock`, `scripts/lib/upstream.sh`, `upstream-bump.sh`, `pin-audit.sh`; `tests/release/test_upstream_bump.py`, `docs/upstream-lock.md`.

  Verify: the bump's tests, which need no build.

## 4. Documents (design D6)

- [x] 4.1 `docs/ci.md`, `docs/install.md`, `docs/undefined-behavior.md`, `docs/optimization.md`, `docs/dev-setup.md`, `docs/kernel.md`, `README.md`; `docs/validation/` gone; `openspec/config.yaml`; `tests/verified-elsewhere.toml`.
- [x] 4.2 Comments that tell of what is gone: the seeds, `config/ccache.conf`, `build.yml`; `flake.nix` with erofs-utils from the stable nixpkgs.

  Verify: no link to a file that is gone; `just check`.

## 5. luci-bwc (design D7)

- [x] 5.1 `patches/luci/0010`, its write-up.

  Verify: `update_file()` built natively with `-fsanitize=undefined`, before and after, over each record's size.

## 6. The proxy's page (design D8)

- [x] 6.1 `luci.orbyt-proxy` answers `log`, the engine's and the services' lines, and `backend_log`, the selected backend's process's; the view shows each under its title; the catalogue; `docs/services.md`.
- [x] 6.2 `test_the_page_fetches_every_subscription` reads the engine's line once the backend has logged the proxied connections.

  Verify: `just check`; the page in a browser on an emulated router; network/proxy-engine in CI with either backend.

## 7. The upgrade's tests (design D9)

- [x] 7.1 `firmware/ab-slots` and `tests/firmware/test_ab_slots.py` from `ab-upgrade`'s; the suites `upgrade`, `slots` and `boot`; `docs/ci.md`.
- [x] 7.2 `VALIDATION_LIMIT` in `tests/orbyt_tests/device/ab.py`: the time every test gives the check of an upgrade image.

  Verify: `tests/build/test_ci.py`; the three jobs' times in CI.

## 8. Verification

- [x] 8.1 CI on the branch: every suite passes on both boards; the times of `upgrade`, `slots` and `boot` in `docs/ci.md`.

  Seen: build 51057206632 on 23abee7 (2026-12-22), every suite and both drills. Two jobs passed on their second attempt, each failed first by a cause outside this change: `storage` on the R4S (containers-follow-data-disk) and `slots` on the R6S (sing-box-default, task 3.5).
- [x] 8.2 The next weekly UBSan run traps nowhere but in its probe.

  Seen: run 52010708937 on 4c0dcbb3 (2026-12-26): no program trapped. 17 of its 40 suites failed all the same, for the tests' own faults: they met what an earlier test had left, as the run takes each module's tests last first, met cron at work, or waited too short for an upgrade.
