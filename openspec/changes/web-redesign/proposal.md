# Proposal

## Why

The maintainer asked on 2026-12-23, during the round that split the repository's files (clear-structure), for more than the same interface in tidier code: "前端不用一比一复刻旧版，你可以有更好设计。" (the front end need not reproduce the old version one to one; you may give it a better design.)

Two things were wrong with the interface as a router's administrator meets it. The theme listed every page of LuCI's menu, close on forty with this image's apps, in one open column longer than most windows, so that finding a page meant scrolling past the others; and its overview was one narrow column of tables on a wide screen, long with the mounts of every container. The image's own pages could draw with LuCI's widgets alone (web-pages D3), which left them one form, a table of names and values: a page's state was spread over its rows, every operation stood in one row of buttons at the foot of the table whatever it acted on, and each Pod, disk and backend was a table row with its buttons in the last cell.

## What Changes

- **The theme's shell.** The menu's groups fold, a filter finds a page by its name, and the light/dark switch and logout are at the foot of the sidebar; the header is a thin line with the page's place and LuCI's indicators.
- **The ground and the cards.** A page's sections are cards on a ground a step darker than they are, in light as they were in dark.
- **The overview** is in rows of cards of one height, from edge to edge at every width, and its storage lists the router's disks alone.
- **Lines** break between words and between the items of a value, on every page: a name stays with its value, a state with what belongs to it, and no table cuts an address or a word.
- **The image's own pages** say their state in one sentence, with the operations on the whole beside it, then show each thing they drive as a card with the operations on that thing, then their settings; what a tool logged is folded until the reader opens it.
- **One stylesheet for the image's own pages**, in the library they share, lays these parts out. It names no color of its own, so the pages still take the look of any theme.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/web-pages`: the order of a page, and the one stylesheet in place of none.
- `firmware/web-theme`: the menu's groups and its filter; the overview's rows; words and pairs whole.

## Impact

- `feed/luci/luci-theme-corona`: the templates, `menu-corona.js`, the styles, icons for the menu's groups.
- `patches/luci`: four patches meant for LuCI: in luci-mod-status the overview's sections by name, each filesystem once and each version whole, in luci-app-qosify a device's facts as pairs.
- `scripts/build.sh`: LuCI's version, on the overview and at every page's foot, names LuCI's branch, not the state of the build's checkout.
- `feed/luci/luci-lib-page`: `page.js`, and `page.css`, new.
- `feed/luci/luci-app-orbyt`, `luci-app-orbyt-proxy`, `luci-app-einat`, `luci-app-tailscale`: their views, their menu entries, which name the stylesheet, and their catalogues. Their backends and grants stay as they are.
- `tests/firmware/test_web_pages.py`, `test_web_theme.py` and the harness's `browser`: the menu, the drawer and the modes used in a browser in CI, where they were looked at by hand, and the overview's rows and the lines' breaks measured there; `tests/verified-elsewhere.toml`.
- `docs/conventions.md`, `docs/services.md`.
- CI builds the firmware of both boards and runs every suite; the toolchain's key stays.
