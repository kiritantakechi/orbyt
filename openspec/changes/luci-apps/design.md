# Design

## Context

- web-pages D1 put the image's pages in one package, `luci-app-orbyt-pages`: six pages, one shared module (`orbyt/page.js`), one menu file, one ACL group, one rpcd backend (`luci.orbyt`) and one catalogue (`orbyt-pages`). Four of the pages are Orbyt's own tools' (orbyt-ab, orbyt-sync, orbyt-data, orbyt-containers); two drive programs from outside, Tailscale and einat. D1 named one app per tool as the alternative, and turned it down for the copies of the shared module it would take.
- LuCI's own apps (`openwrt/luci`'s `applications/`) are one package for each software, `luci-app-<software>`, built with `luci.mk`. Each holds its views under `view/<software>/`, its menu entries in `menu.d/luci-app-<software>.json`, one ACL group of the package's name in `acl.d/luci-app-<software>.json`, where it needs one an rpcd backend `luci.<software>` (luci-app-upnp's `luci.upnp`), and its catalogue `po/*/<software>.po`; it depends on the software it drives. A view draws with LuCI's `form`, `ui` and `dom` and needs no other app.
- `luci.mk` names an app's translations package after the package's name without `luci-<type>-` (`LUCI_BASENAME`, set with `?=`): `luci-app-orbyt` and `luci-theme-orbyt` would both make `luci-i18n-orbyt-zh-cn`. A catalogue's file, and the `.lmo` installed from it, is named after the `.po` file: the theme's was `theme-orbyt`.
- The luci feed has no `luci-app-tailscale` and no `luci-app-einat`; its `luci-app-tailscale-community` is not taken (web-pages D9).
- The image's other pages, the feeds' apps (QoS, honk, DDNS and the rest), are each such an app already.

## Goals / Non-Goals

**Goals:**
- One app for each software a page drives, built and named as LuCI's own apps are, each standing alone; Orbyt's own tools in one app.
- The pages unchanged for the administrator: the same state, operations, settings, look and strings, at the same places in the menu.

**Non-Goals:**
- Changing what a page shows or does, or Tailscale's approach (web-pages D9).
- An app for each of Orbyt's own tools: they are one product, share one module and one backend, and the maintainer asked for them in one package.
- A library package shared by the apps.

## Decisions

### D1: Three apps, each its software's

| App | Software | Pages | Backend | Configurations | Depends on |
|---|---|---|---|---|---|
| `luci-app-orbyt` | Orbyt's own tools | System → Boot slots, System → Release updates, Services → Data disk, Services → Containers | `luci.orbyt` | `orbyt-ab`, `orbyt-sync` | `luci-base`, `rpcd-mod-ucode` |
| `luci-app-tailscale` | `tailscale` | VPN → Tailscale | `luci.tailscale` | none | `luci-base`, `rpcd-mod-ucode`, `tailscale` |
| `luci-app-einat` | `einat` | Network → Full-cone NAT | `luci.einat` | `einat` | `luci-base`, `rpcd-mod-ucode`, `einat` |

An app of one software depends on it, as LuCI's apps do. Orbyt's app does not depend on its four tools: each of its menu entries depends on its tool's file, as before (web-pages D1), so a page shows where its tool is. The pages stay in the menu where they were (web-pages D2), and keep their titles and order.

Alternative considered: one app for each of Orbyt's tools as well (four packages of one product, each with a copy of the module and the backend's helpers, which the maintainer did not ask for).

### D2: Everything of an app named after its software

An app's package is `luci-app-<software>`, which names its ACL group, its menu file and its ACL file; its backend is `luci.<software>`, its views are under `view/<software>/`, a module of its own under `<software>/`, its catalogue is `<software>.pot` and `<software>.po`. An app of one page has the menu entry `admin/<menu>/<software>` and the view `<software>/<software>`: `admin/vpn/tailscale` and `tailscale/tailscale`, `admin/network/einat` and `einat/einat`, as luci-app-upnp has `admin/services/upnp` and `upnp/upnp`. Orbyt's app keeps its pages' names (web-pages D2): `admin/<menu>/orbyt-<page>` and `orbyt/<page>`.

### D3: A backend of fixed operations for each app

Each app's backend holds its operations alone, with the helpers they use: none imports another's. An app of one page reads `status` and acts through operations named after the command they run: `luci.tailscale`'s `login`, `logout`, `up`, `down` and `set`; `luci.einat` reads alone, its settings being einat's uci configuration. `luci.orbyt` keeps its operations' names (web-pages D4), its pages' names before their commands'. What each operation reads, runs and refuses is web-pages D4's and D9's; the auth key of a login from the page is written to `/tmp/luci-tailscale-<time>.key`. einat's state comes from procd's instance (`service list`), as LuCI's Startup page reads it, in place of a scan of the processes.

### D4: No app uses another

Tailscale's and einat's views carry the parts of `orbyt.page` they draw with (the panel a state is drawn in and drawn again, the rows, tables, labels and dialogs) in LuCI's own markup, the same as before, so that the pages look as they did and as Orbyt's own. `orbyt.page` stays the module of Orbyt's app, its four pages' alone; a part none of them uses any longer goes (`footer()`). A test reads each app's files for another app's module, backend or grant (firmware/web-pages).

Alternative considered: the shared parts in a library package that the three apps depend on (Tailscale's app would need a package of Orbyt's to stand).

### D5: The catalogues and the translations' packages

Each app's catalogue holds its own strings, scanned from its files by LuCI's scanner (`build/i18n-scan.pl`) and merged with the translations of `orbyt-pages`: a string two apps show has the same translation in both, which LuCI merges as one.

The theme takes a name of its own, Corona (the maintainer's choice, 2026-12-05): `luci-theme-corona`, every part of it named after it as a LuCI theme's are: `/luci-static/corona`, `themes/corona/`, `menu-corona.js`, `view/corona/sysauth.js`, `luci.themes.Corona`, and the catalogue `corona` with its strings' context. luci.mk's own `LUCI_BASENAME` then names its translations `luci-i18n-corona-zh-cn`, and `luci-i18n-orbyt-zh-cn` is Orbyt's app's. Orbyt's mark and name in the theme's header stay: they are the firmware's (web-theme, "Orbyt's mark"), not the theme's.

Alternative considered: `luci-theme-orbyt` setting `LUCI_BASENAME:=theme-orbyt`, a translations package named by hand where every LuCI package's is luci.mk's.

### D6: Selected beside their software

`config/datapath.seed` selects `luci-app-einat` after `einat`, as it does `luci-app-honk` and `luci-app-qosify`; `config/services.seed` selects `luci-app-tailscale` after `tailscale`, and `luci-app-orbyt` where `luci-app-orbyt-pages` was. `scripts/image-audit.sh` checks that the image holds each app. `config/system.seed` selects `luci-theme-corona` where it selected `luci-theme-orbyt`.

### D7: Tests

`tests/firmware/test_web_pages.py` runs its scenarios for each app: the files without a style, the strings against the app's catalogue and the catalogue on the router, every operation of the app's backend refused without a session, the app's grant naming its backend's operations and its configurations; and the new scenario, the apps in the feed: the feed's apps are these three, each in LuCI's layout, every part named after its software, none naming another's module, backend or grant. The pages' scenarios in their capabilities' modules call each app's backend by its name (`tests/orbyt_tests/device/pages.py`).

## Risks / Trade-offs

- [The parts Tailscale's and einat's views carry drift from `orbyt.page`] → they are small and LuCI's own markup; the browser check looks at the three apps side by side.
- [A bookmark of the old Tailscale or NAT address] → LuCI says the page is not found; the pages are where they were in the menu.

## Migration Plan

None on the router: an upgrade writes a whole slot, and the apps come with it. The old package's name goes from the seeds.

## Open Questions

None.
