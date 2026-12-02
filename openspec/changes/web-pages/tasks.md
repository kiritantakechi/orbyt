# Tasks

## 1. The tests (design D10)

- [x] 1.1 Give the harness a LuCI session of root and a call of a ubus method through LuCI's ubus endpoint with it (`tests/orbyt_tests/device`), with unit tests of the request and the answer's parsing.

  Verify: the unit tests pass; `just check` passes.

- [ ] 1.2 Add `tests/firmware/test_web_pages.py` with the scenarios of `firmware/web-pages` the router and the repository show: no session refused, the grants, every string translated, no stylesheet or style.

  Verify: spec-coverage counts the capability's scenarios covered (the browser's in `tests/verified-elsewhere.toml`); the tests pass on the image of 3.x.

- [ ] 1.3 Add the pages' scenarios to the modules of their capabilities: `tests/firmware/test_ab_upgrade.py`, `tests/release/test_device_sync.py`, `tests/storage/test_data_disk.py`, `tests/services/test_containers.py`, `tests/network/test_nat.py`, `tests/network/test_qos.py`, `tests/services/test_vpn.py`.

  Verify: spec-coverage counts every scenario of the change covered; the tests pass on the image of 3.x.

## 2. The premises (design D4, D8, D9)

- [ ] 2.1 On the emulated R4S with a Pod of two containers: time each reading operation of the backend, and show that a detached command outlives its call and leaves rpcd answering.

  Verify: the outcome recorded here; D4 follows it.

- [ ] 2.2 On the emulated R4S: open the QoS page's sources with the image's qosify (`qosify status`, `qosify-status`, `get_stats`), and the page's checks of the image's configuration.

  Verify: the outcome recorded here; D8 follows it.

- [ ] 2.3 On the emulated R4S: the fields of `tailscale status --json` and `tailscale debug prefs`, logged in to the sandbox's tailnet and logged out.

  Verify: the outcome recorded here; D5's Tailscale page reads them.

## 3. The image (design D1 to D9)

- [ ] 3.1 Add `feed/luci/luci-app-orbyt-pages`: the Makefile, the menu, the ACL group, the backend's skeleton and the shared module `orbyt/page.js`; select it in `config/services.seed`.

  Verify: the R4S builds; the image holds the package, its catalogue and its menu file.

- [ ] 3.2 The Boot slots page, the backend's `slots` and `slot_switch`, and `orbyt-slot status --json` (D4, D5, D7).

  Verify: the slots' scenarios pass on the emulator.

- [ ] 3.3 The Release updates page and `releases`, `release_sync`, `release_check`, `release_upgrade`.

  Verify: the releases' scenarios pass on the emulator.

- [ ] 3.4 The Data disk page, `disk`, `disk_setup`, `disk_adopt`, `snapshot`, and `orbyt-data disks` and `adopt` (D4).

  Verify: the data disk's scenarios pass on the emulator.

- [ ] 3.5 The Containers page and `pods`, `pod`, `pod_logs`, `pod_declaration`, `pods_apply`.

  Verify: the containers' scenarios pass on the emulator.

- [ ] 3.6 The Full-cone NAT page and `nat`.

  Verify: the NAT's scenarios pass on the emulator.

- [ ] 3.7 The Tailscale page and `tailscale` (D9).

  Verify: the Tailscale scenarios pass on the emulator.

- [ ] 3.8 The Simplified Chinese catalogue of the package (`po/templates/orbyt-pages.pot`, `po/zh_Hans/orbyt-pages.po`).

  Verify: "Every string translated" passes.

- [ ] 3.9 Select `luci-app-qosify` in `config/datapath.seed`; give its class colors the theme's palette, light and dark (D8).

  Verify: the QoS scenarios pass; 2.2's outcome holds.

## 4. Verification

- [ ] 4.1 Run the change's tests and the suites of its capabilities on the emulated R4S.

  Verify: every test of the change passes, and the capabilities' other tests still do.

- [ ] 4.2 In a browser on the emulated router: each page in the image's theme and in the stock theme, light and dark, at 1280 and 375 pixels; the switch, the upgrade and the set-up cancelled in their modals; the NAT page refusing a range over the ephemeral ports; the QoS page's classes. Record the browser-verified scenarios.

  Verify: each scenario holds as written; `tests/verified-elsewhere.toml` records them with what was seen.

- [ ] 4.3 `docs/services.md` and `docs/ops.md`: where each page is and what it does, beside the commands.

  Verify: `just check` passes.
