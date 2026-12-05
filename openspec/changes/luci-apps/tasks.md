# Tasks

## 1. The apps (design D1 to D5)

- [x] 1.1 Move Orbyt's own tools' pages to `feed/luci/luci-app-orbyt`: the four views, `orbyt.page`, their menu entries and grant under the package's name, `luci.orbyt` without the NAT's and Tailscale's operations, and the catalogue `orbyt`.

  Verify: the backend compiles and answers its operations under a stand-in for uci and ubus.

- [x] 1.2 Add `feed/luci/luci-app-tailscale`: Tailscale's view standing alone (`view/tailscale/tailscale.js`), its menu entry `admin/vpn/tailscale`, its grant, its backend `luci.tailscale` with `status`, `login`, `logout`, `up`, `down` and `set`, its catalogue `tailscale`; depending on `tailscale`.

  Verify: the backend answers each operation under a stand-in Tailscale CLI; the view parses.

- [x] 1.3 Add `feed/luci/luci-app-einat`: einat's view standing alone (`view/einat/einat.js`), its menu entry `admin/network/einat`, its grant of `luci.einat`'s `status` and of the configuration `einat`, its backend, its catalogue `einat`; depending on `einat`.

  Verify: the backend answers `status` under stand-ins for procd, ip and bpftool; the view parses.

- [x] 1.4 The catalogues scanned from each app's files with LuCI's scanner and merged with `orbyt-pages`' translations; the grants' descriptions translated. The theme renamed Corona, every part of it after its name, so that luci.mk names its translations' package (D5).

  Verify: every catalogue passes `msgfmt -c` with no string untranslated.

## 2. The image (design D6)

- [x] 2.1 Select each app beside its software in `config/datapath.seed` and `config/services.seed`; check them in `scripts/image-audit.sh`.

  Verify: `just check` passes; the pull request's build makes an image with the three apps.

## 3. The tests and the documents (design D7)

- [x] 3.1 `tests/firmware/test_web_pages.py` for each app, with the scenario of the apps in the feed; the backends by name in `tests/orbyt_tests/device/pages.py` and in the pages' scenarios of their capabilities.

  Verify: `just check` passes, spec-coverage counting the new scenario covered; the static tests pass.

- [x] 3.2 `docs/conventions.md`: the rule for LuCI apps; `docs/services.md`: the apps.

  Verify: `just check` passes.

## 4. Verification

- [ ] 4.1 The pull request's run: the image with the three apps, and the system suites on both boards.

  Verify: every job passes.

- [x] 4.2 In a browser on the emulated router, the three apps' pages in place of the old package's, in the image's theme: each page as before, its state followed, Tailscale's and the NAT's under their new addresses.

  Verify: the scenarios recorded in `tests/verified-elsewhere.toml` hold as written for the three apps.
