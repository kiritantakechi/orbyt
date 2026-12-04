# Tasks

## 1. The tests (design D10)

- [x] 1.1 Give the harness a LuCI session of root and a call of a ubus method through LuCI's ubus endpoint with it (`tests/orbyt_tests/device`), with unit tests of the request and the answer's parsing.

  Verify: the unit tests pass; `just check` passes.

- [x] 1.2 Add `tests/firmware/test_web_pages.py` with the scenarios of `firmware/web-pages` the router and the repository show: no session refused, the grants, every string translated, no stylesheet or style; run it in the system suite of `build.yml` (build/ci "Every test in one job").

  Verify: spec-coverage counts the capability's scenarios covered (the browser's in `tests/verified-elsewhere.toml`); the tests pass on the image of 3.x.

- [x] 1.3 Add the pages' scenarios to the modules of their capabilities: `tests/firmware/test_ab_upgrade.py`, `tests/release/test_device_sync.py`, `tests/storage/test_data_disk.py`, `tests/services/test_containers.py`, `tests/network/test_nat.py`, `tests/network/test_qos.py`, `tests/services/test_vpn.py`.

  Verify: spec-coverage counts every scenario of the change covered; the tests pass on the image of 3.x.

## 2. The premises (design D4, D8, D9)

- [x] 2.1 On the emulated R4S with a Pod of two containers: time each reading operation of the backend, and show that a detached command outlives its call and leaves rpcd answering.

  Timed on 2026-12-02 on the R4S emulated without KVM in the cloud, slower than the board by several times, with no Pod declared: `slots` 0.6 s, `releases` 0.8 s, `disk` 1.1 s, `pods` 2.6 s (podman's two listings alone), `nat` 0.1 s, `tailscale` 0.5 s; `release_check` on a 71 MB image 10.6 s, which sysupgrade copies to `/tmp` first. The Pod of two containers is the containers' module's, whose page tests pass in CI's emulator. A sync, a set-up, a Pod's start and a Tailscale login started from the page outlived their calls while the page went on reading. Hence D4: `block info` and `logread` run once a reading, the log picked out by `logread -e`, and the image's check stays a call, as LuCI's own flash page makes it.

  Verify: the outcome recorded here; D4 follows it.

- [x] 2.2 On the emulated R4S: open the QoS page's sources with the image's qosify (`qosify status`, `qosify-status`, `get_stats`), and the page's checks of the image's configuration.

  `tests/network/test_qos.py` reads the three sources as the page does and finds the WAN shaped (CI, both boards); in a browser on 2026-12-02 the page opened in both themes without an error or a warning about the image's configuration. D8 holds.

  Verify: the outcome recorded here; D8 follows it.

- [x] 2.3 On the emulated R4S: the commands D9 runs with the image's Tailscale, logged in to the sandbox's tailnet and logged out: `tailscale status --json` and `get --json`, a login through a link and with a key file, `set`, `down`, a bare `up`, `logout`.

  Checked on 2026-12-02 outside the router, with Tailscale 1.104.5 (the image's is 1.104.6) and headscale 0.29.7, the backend's Tailscale operations run by ucode against them: `get --json` names the settings as `set` takes them; a login without a key leaves its link in `AuthURL` and completes when headscale registers it, after its command stopped waiting too; a login with `--reset` and the settings as flags keeps them; a key file of mode 0600 is read and removed; a new login stops the one that waits; `down` gives `Stopped` and a bare `up` `Running` within a second; `logout` resets the settings to the defaults; the backend refuses a default route, a name that is no DNS label, a login while logged in and a connect while logged out.

  Then on the emulated R4S, with the image's Tailscale 1.104.6, from the page in a browser against the same headscale: a login through the link, the name, the LAN route and the acceptance of routes set, the route approved and shown so within ten seconds, a disconnect and a connect, a logout to the defaults, and a login with a key that kept the settings set before it, no key file left and the key nowhere in the log. The router showed one difference: musl's patterns repeat at most 255 times, so the backend counts an auth key's length apart from its pattern.

  Verify: the outcome recorded here; D9 follows it.

## 3. The image (design D1 to D9)

- [x] 3.1 Add `feed/luci/luci-app-orbyt-pages`: the Makefile, the menu, the ACL group, the backend's skeleton and the shared module `orbyt/page.js`; select it in `config/services.seed`.

  Verify: the R4S builds; the image holds the package, its catalogue and its menu file.

- [x] 3.2 The Boot slots page, the backend's `slots` and `slot_switch`, and `orbyt-slot status --json` (D4, D5, D7).

  Verify: the slots' scenarios pass on the emulator.

- [x] 3.3 The Release updates page and `releases`, `release_sync`, `release_check`, `release_upgrade`.

  Verify: the releases' scenarios pass on the emulator.

- [x] 3.4 The Data disk page, `disk`, `disk_snapshot`, `disk_init`, `disk_adopt`, and `orbyt-data disks` and `adopt` (D4).

  Verify: the data disk's scenarios pass on the emulator.

- [x] 3.5 The Containers page and `pods`, `pod_start`, `pod_stop`, `pod_restart`, `pod_logs`, `pod_declaration`, `pods_apply`.

  Verify: the containers' scenarios pass on the emulator.

- [x] 3.6 The Full-cone NAT page and `nat`.

  Verify: the NAT's scenarios pass on the emulator.

- [x] 3.7 The Tailscale page and `tailscale`, `tailscale_login`, `tailscale_logout`, `tailscale_up`, `tailscale_down`, `tailscale_set` (D9).

  Verify: the Tailscale scenarios pass on the emulator.

- [x] 3.8 The Simplified Chinese catalogue of the package (`po/templates/orbyt-pages.pot`, `po/zh_Hans/orbyt-pages.po`).

  Verify: "Every string translated" passes.

- [x] 3.9 Select `luci-app-qosify` in `config/datapath.seed`; give its class colors the theme's palette, light and dark (D8).

  Verify: the QoS scenarios pass; 2.2's outcome holds.

- [x] 3.10 One naming across the package: each page's view, menu entry and reading operation by one name, each acting operation by its page and the command it runs (D2, D4); every view built from the shared module's parts (D3).

  Verify: the grants' scenario names every operation the backend lists; `just check` passes.

## 4. Verification

- [x] 4.1 Run the change's tests and the suites of its capabilities on the emulated R4S.

  Verify: every test of the change passes, and the capabilities' other tests still do.

- [x] 4.2 In a browser on the emulated router: each page in the image's theme and in the stock theme, light and dark, at 1280 and 375 pixels; the switch, the upgrade and the set-up cancelled in their modals; the NAT page refusing a range over the ephemeral ports; the QoS page's classes. Record the browser-verified scenarios.

  Done on 2026-12-02 but for the QoS page's classes, whose bars need traffic the emulator's WAN does not carry: the page opened without error in both themes. After the review the same day: the switch refused without the U-Boot environment, its button disabled; an upgrade that ended before its reboot said so after three minutes, over its messages.

  Verify: each scenario holds as written; `tests/verified-elsewhere.toml` records them with what was seen.

- [x] 4.3 `docs/services.md` and `docs/ops.md`: where each page is and what it does, beside the commands.

  Verify: `just check` passes.
