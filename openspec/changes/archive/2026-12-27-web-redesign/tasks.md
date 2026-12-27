# Tasks

## 1. The theme (design D1, D2, D3, D7)

- [x] 1.1 The tokens, the cards and the shell; the menu's groups, its filter and the sidebar's foot; icons for the groups.
- [x] 1.2 The overview in rows of cards; LuCI's patches 0011 and 0012, with their write-ups; LuCI's branch in its version.
- [x] 1.3 Lines that break between words and items (design D7); LuCI's patches 0013 and 0014, with their write-ups.
- [x] 1.4 Every widget of LuCI's looked at on the new ground, and every card's padding and distance from the next.

  Verify: on an emulated router, the overview with the readings of a router online (PPPoE, IPv6, leases, containers) at 375, 800, 1024, 1280 and 1600 pixels, light and dark; every page of LuCI's menu at a desktop's width, and those with tables and forms at a phone's; the suite `web`.

## 2. The library and the pages (design D4, D5)

- [x] 2.1 `page.js`'s parts and `page.css`; the menu entries name it.
- [x] 2.2 The seven pages on them, and the terminal's emulator linked by its menu entry.
- [x] 2.3 The catalogues.

  Verify: on an emulated router, each page in both themes, light and dark, at a desktop's and a phone's width, in the states the router has and in ones it lacks; each operation once, and each that asks first cancelled; ESLint; `tests/firmware/test_web_pages.py`.

## 3. The tests (design D6)

- [x] 3.1 The harness's browser drives a page in a window of its own.
- [x] 3.2 The filter, the groups, the drawer, the modes, the overview's rows and the whole words in `test_web_theme.py`; the stylesheet's rules in `test_web_pages.py`; `verified-elsewhere.toml`.

  Verify: the new tests against an emulated router; `just check spec-coverage`.

## 4. The documents

- [x] 4.1 `docs/conventions.md`, `docs/services.md`.

  Verify: `just check`.

## 5. Verification

- [x] 5.1 CI on the branch: every suite passes on both boards.

  Seen: build 51508205599 on 951172e (2026-12-24), every suite and both drills, each job on its first attempt.
