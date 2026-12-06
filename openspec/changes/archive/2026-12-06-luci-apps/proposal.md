# Proposal

## Why

web-pages put every page the image added to the web interface in one package, `luci-app-orbyt-pages` (web-pages D1): the pages of Orbyt's own tools beside those of two programs from outside, Tailscale and einat. On 2026-12-05 the maintainer asked to change that rule: the pages should come as LuCI's own do, one independent package for each software, each with the native support a LuCI app gives (Tailscale's package holding Tailscale's frontend alone), and the features Orbyt provides itself gathered in one package.

## What Changes

- **One LuCI app for each software**, in the image's feed, each built as LuCI's own apps are, with its own menu entries, access grant, rpcd backend, views and Simplified Chinese catalogue, every part named after its software:
  - `luci-app-tailscale`: VPN → Tailscale, its backend `luci.tailscale`; it depends on `tailscale`.
  - `luci-app-einat`: Network → Full-cone NAT, its backend `luci.einat`; it depends on `einat`.
  - `luci-app-orbyt`: Orbyt's own tools, System → Boot slots, System → Release updates, Services → Data disk and Services → Containers, its backend `luci.orbyt`; each page shows where its tool is installed.
  - QoS keeps the feeds' own app, `luci-app-qosify`.
- **No app uses another**: Tailscale's and einat's views draw with LuCI's own widgets directly, in the same markup, order and refresh as before; `orbyt.page` stays the module of Orbyt's own app. The pages look and act as they did.
- **Backends named after their software**: an app of one page reads `status` and acts by its command's verb (`luci.tailscale`'s `login`, `logout`, `up`, `down`, `set`); `luci.orbyt` keeps its operations. Tailscale's login writes its auth key to `/tmp/luci-tailscale-*.key`.
- **The theme takes a name of its own**, Corona: `luci-theme-corona`, every part of it named after it, so that luci.mk names its translations `luci-i18n-corona-*` itself and `luci-i18n-orbyt-*` is Orbyt's app's.
- **Each app selected beside its software** (`config/datapath.seed`, `config/services.seed`) and checked in the image (`scripts/image-audit.sh`).
- **The rule written down**: the web-pages spec gains the requirement, `docs/conventions.md` a section on LuCI apps, `docs/services.md` names the apps.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/web-pages`: the pages as LuCI apps, one for each software and one for Orbyt's own tools; each app's strings in its own catalogue; each app's backend and grant its own.

## Impact

- `feed/luci/luci-app-orbyt-pages` becomes `feed/luci/luci-app-orbyt`, `feed/luci/luci-app-tailscale` and `feed/luci/luci-app-einat`; `feed/luci/luci-theme-orbyt` becomes `feed/luci/luci-theme-corona`.
- `config/datapath.seed`, `config/services.seed`, `config/system.seed`, `scripts/image-audit.sh`.
- Tests: `tests/firmware/test_web_pages.py` for each app, the theme's name in `tests/firmware/test_web_theme.py` and `tests/network/test_qos.py`, the backends by name in `tests/orbyt_tests/device/pages.py` and the pages' scenarios of their capabilities' modules.
- `docs/conventions.md`, `docs/services.md`.
- A router upgraded to an image with the apps has the same pages at the same places but Tailscale's and the NAT's, whose addresses become `admin/vpn/tailscale` and `admin/network/einat`. Its theme becomes Corona on the first boot, as the theme does wherever it first arrives; LuCI's settings keep the entry `luci.themes.Orbyt`, of a theme no longer installed, until it is deleted. Nothing else on the router migrates.
