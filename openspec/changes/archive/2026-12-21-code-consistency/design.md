# Design

## Context

- rpcd's `rc list` (`rc.c`, `rc_list_readdir`) reads an init script line by line while `count <= 10` and counts each line it reads: lines 1 to 11. It takes `START=`, `STOP=` and `USE_PROCD=` at the start of a line there and nowhere else. Without `USE_PROCD` it neither runs the script's `running` action nor reports `running`; without `STOP` it reports none. LuCI's Startup page and `ubus call rc list` show what it reports.
- `docs/conventions.md`'s "Order and naming in a module" asks every shell library module and every harness module to define a helper before the first function that calls it. `just check` has no check of it.
- The shell's function comments follow one form (`# die <text> [lines]: fail with an error`), which nothing checks either.

## Goals / Non-Goals

**Goals:**
- Every rule of `docs/conventions.md` that the audit found broken is enforced by `just check`, and the code passes it.
- Code that does the same thing says it the same way.

**Non-Goals:**
- Renaming what #31's names pass settled, or the tests' own naming.
- The device code's order: its programs are short, and its init scripts' functions are rc.common's hooks.

## Decisions

### D1. An init script's opening

Line 2 is `# <name>: <purpose>`, the name the script is installed under (`/etc/init.d/<name>`: the file's name, or the package's for a feed's `files/init`). Then `START`, `STOP` when the service stops at all, and `USE_PROCD`, in that order, each after its `SC2034` directive, all within the first eleven lines; a file-wide shellcheck directive may stand before them. What more the header has to say, and the libraries it sources, come after the settings. `skeleton` checks every file of the feed and the image whose first line is `#!/bin/sh /etc/rc.common`; the eleven lines are `RC_SETTINGS_LINES` in `check.sh`.

Alternatives: one directive for the whole file instead of one per setting would leave room, but would hide `SC2034` everywhere in it.

### D2. A comment names every shell function

`skeleton` takes the first line of the comment block directly above each function of `scripts/*.sh` and `scripts/lib/*.sh`: it starts `# <name> ` or `# <name>:`. A directive may end the block (`manifest_write`'s `SC2154`).

### D3. `order`: helpers before their callers

`order-check` (`orbyt_tests.model.order_check`, beside `lib_check`) reads every Python module under `tests/` and every shell script and module under `scripts/`. A Python function or class calls a module-level function or class when it reads its name outside annotations, and no parameter or variable of its own takes the name; a shell function calls one when its name is a word of its body outside comments. Each function defined below one that calls it is a problem, named with the file and both functions. Module-level code (a script's main part, a fixture's decorator) is no caller: it runs after every definition.

Alternatives: a ruff rule (there is none), or the shell's part in `lib-check`: one check for one rule reads better in `just check`'s report.

### D4. One way for the rest

- Options that all take a value: `while [ "$#" -gt 0 ]`, `[ "$#" -ge 2 ] || usage` at the top, `shift 2` at the end (upstream-bump); options among flags check their value in their own branch (release-publish, release-keys).
- A script that cleans up on its way out leaves on a signal with 128 and the signal's number: `HUP` 129, `INT` 130, `TERM` 143, as a shell killed by it would.
- A feed makefile: `PKG_NAME`, `PKG_VERSION`, `PKG_RELEASE`, its source, `PKG_MAINTAINER`, `PKG_LICENSE`, `PKG_LICENSE_FILES`, as OpenWrt's packages feed writes it.

### D5. The menu in one case

Every entry of LuCI's menu starts with a capital, LuCI's own and those of the apps the image takes from LuCI and daeuniverse, but luci-app-honk's `honk` and luci-app-qosify's `qosify`, whose projects write their names in lower case. A patch to each app names the entry, and the heading of its page, as the rest of the menu would: Honk, after its software, as Tailscale is; QoS for qosify, after what it does, as the Network menu's other entries are (Firewall, DNS, Full-cone NAT). Both are `Inappropriate [policy: ...]`: the projects' own spelling is theirs to keep. A test reads the menu entries of the image's root filesystem, so an app the image takes in later is held to it too.

Alternatives: `Qosify`, a capital alone, reads as no word; the menu entry alone, without the heading, would leave the page and its entry named apart.

## Risks / Trade-offs

- [Each changed init script or collector moves its package up a release] → Its installed file changed: the rule of `docs/conventions.md`. The makefiles' new order changes no installed file and no release.
- [`order-check` reads names, not calls: a function that only names another, as a value or, in the shell, inside a string, counts as calling it] → It errs toward the reader's order, which is the rule's point.
- [The menu's test reads a built image, so it fails on main's image until this change's is built] → It runs on the image the change builds, in CI's system tests.
