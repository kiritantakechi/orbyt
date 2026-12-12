# Proposal

## Why

`docs/conventions.md` states rules that no check enforces, and the code has drifted from three of them since they were written (audit of 2026-12-12, on #31's tree):

- **Init scripts.** "An init script names itself and its purpose on the line after the shebang, then sets START, STOP and USE_PROCD": rpcd's list of services (`rc.c`) reads those settings from an init script's first eleven lines alone. einat, orbyt-sync and orbyt-containers set `USE_PROCD` past them, after a long header or a sourced library, so `ubus call rc list` reports none of the three as running and orbyt-containers without its `STOP`. honk's header names the limit; nothing else does.
- **Order.** "Each helper before the first function that calls it": ten functions of seven test and harness modules, and one of the shell library (`manifest_files_check`), come after a function that calls them.
- **Function comments.** Every shell function is introduced by a comment that names it, `# name <args>: what it does`, but eight: `require_linux`, `require_root`, five scripts' `usage` and release-keys' `finish`.

Smaller differences the audit found between code that does the same thing:

- release-sign loops on `[ "$#" -ge 2 ]` and config-push matches `"$#:$1"`, where the other scripts whose options all take a value check each option's value inside one loop.
- release-keys leaves on `HUP`, `INT` and `TERM` with status 1, `scratch_dir` on `INT` with 130 and on `TERM` with 143, and traps no `HUP`.
- Four of the feed's makefiles name `PKG_LICENSE` before `PKG_MAINTAINER`, twelve the other way, as OpenWrt's packages do.
- The hwmon collector names its fixed path in lower case with `let`; two of the theme's script headers are wrapped or spaced unlike the rest.
- Every entry of the web interface's menu starts with a capital but two, which the feeds bring: Services → honk (luci-app-honk) and Network → qosify (luci-app-qosify), and their pages' headings with them.

## What Changes

- The three init scripts set what rpcd reads where it reads it; every init script has the same opening: its name and purpose, then its settings, then what more there is to say and what it sources.
- `skeleton` checks every init script's opening and settings, and every shell function's comment.
- A new check, `order` (`order-check`), fails on a function of a Python or shell module defined below a function that calls it; the eleven move up.
- The eight shell functions get their comments; release-sign and config-push parse options as upstream-bump does; release-keys and `scratch_dir` leave on `HUP` with 129, `INT` with 130 and `TERM` with 143; the four makefiles name their maintainer first; the hwmon collector's `ROOT`; the theme's two headers.
- daeuniverse patch 0004 names honk's entry and page Honk, luci patch 0008 qosify's QoS, and a test of the image holds every menu entry to a capital.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality/code-standards`: three new requirements, "Every shell function introduced by its name", "Init scripts set what rpcd reads where it reads it" and "Modules read top-down".
- `firmware/web-pages`: a new requirement, "A menu in one case".

## Impact

- `feed/`: the init scripts of honk, einat, orbyt-sync and orbyt-containers and the hwmon collector, each package up one `PKG_RELEASE`; the makefiles of bpf-linker, doona, einat and honk; luci-theme-corona's `menu-corona.js` and `sysauth.js`.
- `scripts/`: `check.sh` (`skeleton`, `order`), `lib/core.sh`, `lib/manifest.sh`, config-push, release-keys, release-publish, release-sign, upstream-bump.
- `patches/`: daeuniverse 0004, luci 0008.
- `tests/`: `orbyt_tests/model/order_check.py` and its entry point, seven modules reordered, three quality tests, a test of the menu in `firmware/test_web_pages.py`.
- `docs/conventions.md`: the checks' table, the init scripts' opening, the order check, the menu's capitals; `docs/services.md`: Network → QoS.
