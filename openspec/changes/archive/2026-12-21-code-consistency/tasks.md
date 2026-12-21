# Tasks

## 1. Checks (design D1–D3)

- [x] 1.1 `skeleton`: every init script's opening and settings, every shell function's comment.
- [x] 1.2 `order-check` and `just check order`.
- [x] 1.3 Three quality tests, one per new scenario.

  Verify: on #31's tree, `skeleton` names einat, orbyt-sync and orbyt-containers' settings past line 11 and the eight functions, and `order-check` names the eleven functions; `just check` passes once they are fixed.

## 2. The code (design D1, D4)

- [x] 2.1 The init scripts of honk, einat, orbyt-sync and orbyt-containers; their packages up one release.
- [x] 2.2 The eleven functions moved up; the eight comments.
- [x] 2.3 Option parsing of release-sign and config-push; the signals of release-keys and `scratch_dir`; the four makefiles; the hwmon collector (orbyt-metrics up one release); the theme's two headers.

  Verify: `just check`, `just unit-test` and `quality/test_code_standards.py` pass.

- [x] 2.4 daeuniverse 0004 and luci 0008: Honk and QoS in the menu and over their pages; `test_every_entry_of_the_menu_starts_with_a_capital`.

  Verify: both series apply with `git am` on their pinned trees; on the R4S image of main, the test names `admin/services/honk` and `admin/network/qosify` alone.

## 3. On the router

- [x] 3.1 `ubus call rc list` reports einat, orbyt-sync and orbyt-containers with `running`, and orbyt-containers with its `stop`, on both boards in CI.
- [x] 3.2 The menu's test passes on both boards' images in CI.

## 4. Documents

- [x] 4.1 `docs/conventions.md`: the `order` check in the table, the init scripts' opening, the function comments.
