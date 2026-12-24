# Code standards

Every rule is enforced by `just check`; the `check` workflow in CI runs the same command and fails if it does not pass. `just fmt` does the formatting and maps one-to-one onto the format checks in `just check`. Both commands run on Linux and on macOS on Apple silicon (Nixpkgs builds nothing for Intel Macs since 26.11), with the tools provided by `nix develop .#quality`; on NixOS they automatically run inside `orbyt-test-fhs`, because the Python tools that uv installs are generic Linux binaries.

## Rules and checks

The "Check name" column in the table below uses the names that `scripts/check.sh` prints; the two correspond one-to-one.

| Rule | Check name | Formatter |
|---|---|---|
| Shell script format: POSIX dialect, tab indentation, indented case branches (`.editorconfig`) | `shfmt` | `shfmt -w` |
| Shell script static analysis: `shell=sh`, all optional checks except `require-double-brackets` (`.shellcheckrc`) | `shellcheck` | — |
| Nix format | `nixfmt` | `nixfmt` |
| GitHub Actions workflows, including shellcheck of their `run:` blocks | `actionlint` | — |
| GitHub Actions workflows' security: zizmor's default audits, offline, one turned off with its reason in `.github/zizmor.yml` | `zizmor` | — |
| All text: UTF-8, LF, final newline, no trailing whitespace, indent style (`.editorconfig`) | `editorconfig-checker` | — |
| No secrets in history or in files about to be committed | `gitleaks` | — |
| Build steps must not execute or apply downloaded content, and must not modify upstream files in place with `sed -i` | `forbidden-patterns` | — |
| Script skeleton, and one-to-one naming between scripts and just recipes; a comment naming every shell function; an init script's opening (see Device code) | `skeleton` | — |
| Shell library: every script and module loads the modules whose functions it calls, and every library function has a caller | `modules` | — |
| A module's functions in order: each defined before the first function that calls it, in the tests' Python and in the scripts and modules (see Order and naming in a module) | `order` | — |
| Files of the repository that the README, `docs/`, the specs and `tests/verified-elsewhere.toml` name: each is there; an upstream's file they name is listed in the check | `paths` | — |
| Packet marks of the configuration templates against `config/marks.tsv` | `marks` | — |
| Board descriptions against their schema (`boards/*.json`) | `board-schema` | — |
| Python format (`tests/`) | `ruff-format` | `ruff format` |
| Python static analysis: `select = ["ALL"]`, with exclusions listed in `tests/ruff.toml` together with their reasons | `ruff-check` | — |
| Python type checking: all rules treated as errors (`tests/ty.toml`) | `ty` | — |
| Test harness layering: no module imports from a layer above its own (`tests/tach.toml`) | `tach` | — |
| LuCI JavaScript (`feed/luci`): ESLint's recommended rules, every one an error, each file linted inside the wrapper LuCI loads it in, so a `require` directive declares its name (`feed/luci/eslint.config.mjs`) | `eslint` | — |
| Device ucode (the feed's programs, modules and rpcd plugins, the theme's templates, config-push's device side) compiles with the ucode OpenWrt pins, and imports only what the repository's modules export; Linux only, as Nixpkgs builds no ucode for macOS | `ucode` | — |
| Rust format (`crates/`), at the quality shell's rustfmt | `rustfmt` | `cargo fmt` |
| Rust static analysis: the workspace's lints (`crates/Cargo.toml`, `crates/clippy.toml`), clippy's pedantic group among them, every warning an error, at the quality shell's Rust, which is the workspace's minimum; Linux only, as the daemons build for Linux alone | `clippy` | — |
| Spec-to-test structure: markers point to existing scenarios, one test per scenario, directory rules (r4s-build-foundation D13) | `spec-coverage` | — |
| Specs and changes: OpenSpec's strict validation, and the lifecycle actions of `openspec/config.yaml` | `openspec` | — |

The repository's own checks, `forbidden-patterns`, `skeleton`, `modules`, `order`, `paths`, `board-schema` and `ucode`, are one command of the test harness's, `code-check <name>`, with a module for each in `tests/orbyt_tests/model/checks`, whose docstring says what it holds the code to; a new one is a module there and a line in its table.

Files exempt from these rules, listed once, in `repo_files` (`scripts/lib/quality.sh`), from which every check takes its files: `patches/` and `docs/upstream/` (upstream patches are kept verbatim), and `.agents/` and `.claude/` (tool-generated: OpenSpec's skills, which `.claude/skills` links to). editorconfig-checker also leaves out the lock files, which their tools write. OpenWrt package `Makefile`s, and the `.mk` files they include, mix tabs and two spaces by upstream convention, so their indent style is not checked.

## Script skeleton

Every script under `scripts/` is organized in this order:

```sh
#!/bin/sh
# <name>: <one-line purpose>.
# Usage: scripts/<name>.sh [args]
# (optional further comment lines)
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use <module>...   # the library modules it calls beyond core, if any

<argument parsing>
require_linux; tree=$(workdir_tree); ensure_fhs build "$@"   # only the guards it needs
<main>
```

- `<name>` matches the file name; the second line ends with a period.
- A script checks its usage with its arguments, before the guards; but a build entry point that fetches or compiles source (`fetch`, `patch`, `config`, `build`, `toolchain-build`) refuses a host that is not Linux before anything else, a missing argument included (build/environment, "Build only on Linux hosts").
- Scripts must be executable. The library modules under `scripts/lib/` are sourced, not executed, and are not executable; their first two lines are `# <module>: ...` and `# Usage: ...`.
- The exit status of a command substitution must not be swallowed (shellcheck's `check-extra-masked-returns`): assign it to a variable first, then use the variable.
- POSIX sh has no local variables. Variable names used inside a function must not clash with the caller's; when isolation is needed, use a subshell.
- A script's own constants are named in capitals and set before it reads its arguments (`CHECKS` in `check.sh`, `FORMATTERS` in `fmt.sh`).

## Shell style

What the scripts and modules under `scripts/` say one way:

- **Failing and reporting.** A script fails with `die <text>` and says what it does or found with `info <text>`, both on standard error. What a check found goes as a second argument, one finding a line, which both print indented below the text: `die "defconfig dropped or changed these seed lines:" "${missing}"`.
- **Printing a value** takes `printf '%s\n'`; `echo` prints fixed text only, since `echo` treats a value that starts with `-` or holds a backslash differently from shell to shell.
- **A flag** that a script keeps for itself holds `0` or `1` and is tested with `-eq`; a value from outside, an argument, a variable of the environment or a setting, is compared as the string it is.
- **An order that matters**, a list that is printed, compared or checksummed, comes from `LC_ALL=C sort`, so that every host sorts alike; the awk programs beside the modules run under `LC_ALL=C` too.
- **A function** is introduced by a comment whose first line names it, then its arguments and what it does: `# die <text> [lines]: fail with an error`.
- **Options** that all take a value are read in one loop that checks each has its value first, `[ "$#" -ge 2 ] || usage`, and shifts both (`upstream-bump.sh`); a flag among them shifts alone, and an option beside it checks its value in its own branch (`release-keys.sh`).
- **A signal** ends a script that cleans up on its way out as it would end a shell: `HUP` with 129, `INT` with 130, `TERM` with 143 (`scratch_dir`).
- **A suppression says why**, here and in every other file: a shellcheck directive, a `noqa` or a `ty: ignore` gives its reason after a second `#` on its line, or in the comment above it when the line cannot hold it. Of a run of the same directive, as on an init script's `START`, `STOP` and `USE_PROCD`, the first gives it.
- **A wrong command line** fails with `usage`, which prints the arguments the script's own `# Usage:` line names: the header says them once.

## Naming

- **Pipeline stages** use a single verb: `fetch`, `patch`, `config`, `build`, `test`, `check`, `fmt`.
- **Operations on a specific object** use "object-verb": `image-audit`, `toolchain-build`, `release-sign`, `config-push`, `upstream-bump`, and the rest of `just --list`.
- **A recipe named by its object alone** lists or checks it: `boards`, `marks`.
- **Paired operations** have symmetric names: `mount`/`unmount` (`workdir-`), `pack`/`unpack` (`toolchain-`, `emulator-`), `check`/`fmt`.
- **A check's name is its recipe's** where it has one: `just check marks` runs what `just marks` runs.
- **Every script has a just recipe of the same name**, and conversely every just recipe (except `default`) has a script of the same name; `skeleton` checks this. Just recipes are grouped into `build`, `image`, `test`, `quality`, `release`, `ops`, `ci` and `workdir`.
- **Environment variables** all use the `ORBYT_` prefix.

## Shell library modules

The scripts' shared functions live in `scripts/lib/`, one module per domain. A script loads core by its path and the other modules it calls by name, on one `use` line after core's; a module loads what it depends on with a `use` line of its own, and `use` loads each module once.

| Module | Domain |
|---|---|
| `core` | The repository's place (`REPO_DIR`), messages (`die`, `info`, and `message`, which both print through; `usage`, which fails with the arguments the script's header names), `use` and `loaded_modules`, the host and environment guards (`require_linux`, `require_root`, `ensure_fhs`), the build tree (`workdir_tree`), a script's scratch directory (`scratch_dir`), a checksum of the standard input (`sha256`), the build's job count (`build_jobs`) |
| `boards` | The board descriptions (`BOARDS_DIR`, `board_ids`, `board_field`, `require_board`) and the table of them the A/B hooks read |
| `tree` | The build tree: whether there is one (`require_tree`) with its sources (`require_sources`), links into it, files written only when they change, the one path a pattern names (`sole_path`), a value its makefiles evaluate (`makefile_value`), its configuration, read as its option lines (`config_options`), its outputs and the packages it no longer builds, the logs of its failed builds, and moving its checkout |
| `kmods` | The kernel modules a configuration selects and the built kernel has nothing of, whose packages are empty |
| `seeds` | A configuration composed from a profile's and a board's seeds; the LAN's address and subnet, which the system seed sets |
| `cache` | The compiler caches the tree links to: running them, their statistics and their trimming |
| `toolchain` | A tree's toolchain: the record of what it was built with, which part of it the record no longer names, whether it is the one every board shares (`require_toolchain`), and the stages of a build that built any of it |
| `timing` | A build's time log, and the report of where its time went |
| `warnings` | The UB-indicative warnings (`UB_WARNINGS`): read from a build's logs, recorded, and gathered for an image |
| `upstream` | The sources pinned in `upstream.lock` (`LOCK_FILE`), fetched and patched |
| `manifest` | A build's manifest: the commit it was built from, its writer, its facts, settings and compiler flags, and the check and checksums of the files it lists; a directory's own checksums (`write_checksums`) |
| `audit` | An audit's findings, a line for each as it holds or not (`audit_expect`), and its verdict (`audit_end`) |
| `quality` | The files the code standards read (`repo_files`, `format_files`), the tools a script was asked to run (`chosen`), the tests' virtual environment (`use_tests_venv`), and what goes before the tools run (`quality_prelude`) |
| `suites` | The system tests' suites (`tests/suites.toml`): their names and a field of one |
| `registry` | The toolchains the container registry keeps, by their cache keys |
| `runs` | Which changes run the build workflow, read from the workflow's own path list, and which commits a newer run supersedes |
| `github` | The GitHub repository the scripts talk to: CI's, or the clone's own |

- **The tree is an argument.** `workdir_tree` checks `ORBYT_WORKDIR` and prints the tree's path; a script keeps it in its own variable, `tree=$(workdir_tree)`, and every function that works on a tree takes it first and checks it. The only globals are core's and each module's constants, derived from the repository's place.
- **A module starts from core**, and says so: `: "${REPO_DIR:?load scripts/lib/core.sh first}"` after its header, before its `use` line.
- **An awk program of more than ten lines** is a file beside its module (`ub-warnings.awk`, `image-logs.awk`, `merge-seeds.awk`, `stale-packages.awk`, `empty-kmods.awk`), which the function runs with `awk -f` and the unit tests run directly; a shorter one stays inline.
- **`modules`** fails on a call of a library function that the modules a file loads do not provide, and on a function that no script, module, test, workflow or recipe calls. The toolchain's cache key hashes the modules its scripts load.

## First-boot defaults

A uci-defaults script runs at every slot's first boot, over a configuration an upgrade carried over too, where the image's own defaults must leave an administrator's choices alone:

- **The image's defaults** for the packages it takes from upstream are one script, `90-orbyt-defaults` (first-release-baseline D1): a function for each subject, one commit, and one marker, `/etc/orbyt-defaults`. A configuration that has the marker is left as it is; the script writes it last, and keep.d carries it through upgrades with the configuration.
- **A default a later release brings** is a script of its own, numbered after it, with a marker of its own named after it and on the same keep.d list, so that a router an earlier release configured takes it once. A default's new value goes the same way; the first script then sets it too, for a fresh configuration.
- **A package of Orbyt's own feed** ships its defaults itself (`80-orbyt-data`, `82-orbyt-sync`, `83-orbyt-proxy`), each setting only what its configuration lacks, with no marker.

A default never edits another package's file in place: what a package offers no option for, a patch to that package states.

## Device code

The code that runs on the router, in busybox's shell, in ucode and as procd's init scripts, says these things one way:

- **A command fails one way**: a shell command with its `die`, a ucode program with its `fail(message)`, each naming the command on standard error and leaving with status 1. Busybox has one `echo`, which prints values there as well.
- **Structured data is ucode's**: JSON, a manifest or what ubus answers is read in ucode, never with jsonfilter, jshn or the package manager's files (`forbidden-patterns`).
- **A ucode program or module** starts with `'use strict';` after its header comment (but the metrics exporter's collectors, fragments that it runs in its own scope), names its fixed values, paths, patterns and limits, in capitals with `const` and its variables with `let`, and writes strings in single quotes and arrays with a space inside the brackets (`[ 'reboot' ]`), as LuCI's own code does. Above every function, a comment names it with its arguments and says what it does: `// fail(message): say what went wrong, and stop.`
- **An init script** names itself and its purpose on the line after the shebang, then sets `START`, `STOP` if the service stops, and `USE_PROCD`, in that order, within its first eleven lines: rpcd's list of services reads no further, and says nothing of whether a service runs when it finds no `USE_PROCD` there. What more its header has to say, and what it sources, follows them.
- **A package whose installed files change** moves up one `PKG_RELEASE` in the same change, so that the version on the router tells which files it holds; a LuCI package takes its version from luci.mk.

## Test harness layers

The test harness, `tests/orbyt_tests`, is four packages, layered from the bottom up. A module imports only from its own layer and the layers below it, type-checking imports included; `tach` checks it with `tests/tach.toml`, which declares the layers and nothing more. A report means a module in the wrong layer, and is fixed by moving code, never by an exception in `tach.toml`.

| Layer | Holds | A new module goes here when it |
|---|---|---|
| `model` | The repository and the build's and the release's outputs as data, and the harness's own utilities: the markers, the board descriptions, the specs and their coverage, the patches, the data files' schemas (`data`, `outputs`), the release keys | starts no process of the sandbox and no emulator, and touches no router |
| `sandbox` | The network around the board: the namespaces, the ISP, the emulated internet with its CA and servers, the Releases stand-in, the test app image | builds or runs the board's surroundings |
| `device` | The emulator and the router under test: its disks and slots, the traps of a ubsan build, its trust in the session's CA and keys | acts on the emulator or the router |
| `services` | The router online and what runs on it: the datapath, the VPNs, the app, the upgrade drill, the pushed configuration | needs the router online |

The package root exports `spec` alone, which every test imports. The tests themselves are no layer's: a test may use every layer. Code that acts on the router belongs to `device` even when the data it puts there comes from below, as `device/trust.py` puts the sandbox's CA and the release keys on the router.

What a test needs beyond the repository, its marks say, so that a suite deselects what it cannot run rather than a test skipping itself: `build_tree` a test that reads the build tree, `test_environment` a module that needs `orbyt-test-fhs`, its tools or a namespace's root, and `emulation`, which the marker plugin sets on every test whose fixtures read a build's emulator files. `just unit-test` runs the unit tests without any of the three.

A test waits for a condition with `model.poll.until`, whose probe answers with content once the condition holds: an empty answer, whether `None`, `False`, zero, an empty string or an empty collection, means not yet, as in an `if`. So a probe may return a command's output, a list of matches or a status field as it is, and a wait cannot end on the empty output of a command that found nothing. A claim that something stays so for a while, a service that keeps answering or a program that waits and asks nothing, is checked throughout that while with its counterpart `model.poll.holds`, which fails on the probe's first empty answer. A bare `time.sleep` only paces: a gap between connections, a window a count is taken over.

What every service's tests ask of the router, the router answers once, in `device`: a service's instances as procd lists them (`Router.instances`, `Router.pids`), a batch of settings applied and committed, or reverted when uci refuses a line of it (`Router.uci`), a file's mode and owner (`Router.listed`), the system log's lines of one writer (`Router.log`), every process's arguments (`device.arguments.command_lines`), and a path in its scratch directory (`device.paths.scratch`). A service's module adds what is that service's alone: its names, its template's batch (`services.config.batch`), its waits.

Every text I/O of the tests names its encoding, `encoding="utf-8"`, and a process's takes it in place of `text=True`: the interpreter's default is the locale's once UTF-8 mode is off. The tests' Python warns of a call that names none (`PYTHONWARNDEFAULTENCODING`, which `use_tests_venv` sets), and `tests/pytest.toml` makes that warning an error in the tests' own modules, so the test that makes the call fails.

## What goes in a file

A file has one subject, which its name and its first line give. Its length is no measure: one that has grown is split when it holds several subjects, and stays whole when it holds one (clear-structure). A split goes the same way everywhere:

- **A module that holds several topics becomes a directory of its name**, with a module for each topic, and keeps for itself what joins them: `mdns.rs` with `mdns/`, `push/services.uc` with `push/services/`, a capability's `test_<capability>.py` as `<capability>/test_<topic>.py`.
- **Parts that do the same work have the same names and the same order**: the proxy's backends (`honk`, `sing_box`) each render a `node`, a `group`, `dns` and a `route`; the discovery protocols (`mdns`, `wsd`) each are the loop that serves them, a `responder` and their format; a format that is read and written has `read` and `write`.
- **What several parts need goes below them**, in a module they all load, never in one of them for the others to reach into.

| Where | How it is split |
|---|---|
| `.github/workflows` | A workflow for each thing that starts by itself, and one for each stage they share, called with its inputs; steps that several jobs repeat are an action (`docs/ci.md`) |
| `nix/` | A list of tools or a package to a file; `flake.nix` says which shells and packages they make |
| `scripts/` | A script is its steps, a function each; what two scripts need is a library module; a program for the router is a directory beside its script, `<script>.d` (`config-push.d`: `receive.sh`, `push.uc` and the modules `push.*`) |
| `tests/<domain>` | One module for a capability, or a directory of one for each topic, whose `conftest.py` holds the fixtures they share (clear-structure D4); `tests/suites.toml` puts each in a suite |
| `feed/luci` | A view to a page, and in an app of several pages a backend's module to a page; the theme's styles, a part for each kind of widget (see LuCI apps) |

## Order and naming in a module

Every script and module of the shell, every harness module and every test module reads top-down, in this order:

1. what it is for: its header comment, or its docstring;
2. what it depends on: its `use` line, or its imports;
3. its constants;
4. its functions, each helper before the first function that calls it, so that a reader meets nothing undefined; `order` fails on one that comes after its caller.

A harness module's constants cannot be written to, since its threads share them: a mapping is a `frozendict`, a set a `frozenset`, a sequence a tuple, and a function that takes one reads it as a `Mapping`. A record is a dataclass with `slots=True`, frozen unless the test fills it in as it goes.

Operations that come in pairs are named and placed alike: `toolchain-pack` and `toolchain-unpack`, `workdir-mount` and `workdir-unmount`, `read_json` and `write_json`, `trust_ca` and `trust_keys`. A name says what a function returns or does, in its domain's words. What a change replaces goes in the same change, without an alias for the old name.

## Rust daemons

Orbyt's own daemons are Rust, in one workspace, `crates/` (rust-daemons D1): a crate for each daemon, named after it, and `orbyt-daemon` for what they share: the flags every daemon takes and its run from the command line to the exit status (`Daemon`), the log, the signals that stop it, how a failure is reported, the waits and randomness of the loops, and base64. They follow the rust-style standard: edition 2024, the workspace's lints, no `unsafe` (`unsafe_code = "forbid"`), no `unwrap`, `expect` or `panic!` outside the tests, a `thiserror` enum for each failure that is told apart, and `lexopt` for the command line. Async code runs on compio, on io_uring where the kernel has it and epoll where not, one thread for each daemon. The workspace's minimum Rust is the quality shell's (`nix/quality-tools.nix`); the image builds with OpenWrt's, which is newer. `feed/utils/orbyt-daemons` builds every daemon into a package of its own, from the workspace with its `Cargo.lock`. `docs/supply-chain/orbyt-daemons.md` reviews every crate, and a change of `Cargo.lock` repeats its checks: `just unit-test` holds the two together. `just unit-test` runs the crates' tests on Linux, before the harness's.

What a daemon decides is apart from what it sends: what a message says and what follows from it are functions of their own modules, with no socket and no clock (`mdns/records.rs`, a format's `read` and `write`), which the tests ask directly.

## LuCI apps

The image's own pages come as LuCI's own apps do (firmware/web-pages, luci-apps D1):

- **One app for each software** a page drives, `feed/luci/luci-app-<software>`, with that software's pages alone, and depending on the software; Orbyt's own tools share one, `luci-app-orbyt`, whose pages each show where their tool is installed. A page for a new tool of Orbyt's goes in `luci-app-orbyt`; a page for a program from outside goes in an app of its own, unless the feeds already have one, as qosify's; and a tool of Orbyt's that drives programs from outside has its page in an app of its own, named after the tool: the proxy's engine, `luci-app-orbyt-proxy`, whichever backend runs the proxy.
- **Every part named after the software**: the menu entries in `menu.d/luci-app-<software>.json`, the ACL group of the package's name in `acl.d/luci-app-<software>.json`, the rpcd backend `luci.<software>`, the views under `view/<software>/`, a module of the app's own under `<software>/`, the catalogue `po/templates/<software>.pot` and `po/zh_Hans/<software>.po`. An app of one page has the menu entry `admin/<menu>/<software>` and the view `<software>/<software>`; its backend reads `status` and acts by the verb of the command it runs.
- **A menu entry starts with a capital**, as LuCI's own do, whoever's app it is: a page named after its software takes the name with a capital (Tailscale), and one named after a daemon or a tool may name what it does instead (QoS for qosify, Proxy for orbyt-proxy); a patch to a feed's app does it where the feed does not.
- **No app uses another**: not its module, its backend or its grant. What they share is a library, as LuCI's own `luci-lib-*` are, `luci-lib-page` (shared-parts D1): the module `page`, whose parts a view draws with, the stylesheet `page.css`, which lays them out, and the ucode module `luci.page`, with which a backend runs commands, detaches them and answers. A part two apps would each write goes there.
- **A page has one order** (web-redesign D5): its `summary`, the state in a sentence with the operations on the whole beside it; then each thing it drives, as `cards` or a `table`, with the operations on that thing; then its settings. An operation stands beside what it acts on, and a tool's messages are a `log`, folded until the reader opens it.
- **A view draws with LuCI's own widgets** and markup, through `page`, and has no style of its own (web-redesign D4). Its menu entry names the library's stylesheet, `"css": "page.css"`, which holds layout alone and takes every color from the variables that LuCI's stock theme sets, so that the page is right in any theme; the terminal's names its emulator's, xterm.js's, for the terminal's cells (rust-daemons D2). A new part goes in `page.js` with its rules in `page.css`.
- **A line's end parts nothing that is read together** (web-redesign D7): a value with its state is a `page.line()`, and names with their values are LuCI's list of them, `ui.itemlist()`, never a sentence that joins them with commas.
- **An operation fails one way** (shared-parts D2): its answer is `{ ok: true }` or `{ error }`, the failure's name, with `output`, what the command said, where one ran. A view declares its backend's operations with `page.operations()`, which names the failures, and the button or the dialog that ran one shows them; no view reads `error` itself. A state that cannot be read says so in a field of its own.
- **A backend holds up nobody** (failure-paths D16): rpcd serves one call at a time, so a plugin hands it its operations through `served()` of `luci.page`, which runs each call in a process of its own beside rpcd. What may take rpcd's limit, 30 seconds, is `detached()`, and the page follows it through the state it reads. A backend keeps nothing from one call to the next.
- **A view draws without its state** (failure-paths D16): `render()` makes the panels, and `page.follow()` reads the state and draws it in them. Settings that are not UCI's come from the state, through `page.settings()`.
- **A daemon of Orbyt's own** may serve a page of `luci-app-orbyt` itself, over a ubus object named after it, `orbyt.<daemon>`, which the app's grant names beside `luci.orbyt` (the terminal's, `orbyt.terminal`, and `:subscribe` to the objects of its terminals).
- **The catalogue** is LuCI's scanner's (`build/i18n-scan.pl` of the luci feed, run on the app as `applications/luci-app-<software>` and on the library as `libs/luci-lib-page`), merged into the package's `.po` with `msgmerge --no-wrap -N`, its header kept. A string several apps show has the same translation in each.
- **A backend of several pages** has a module for each, `ucode/<software>/<page>.uc`, installed as `luci.<software>.<page>`, which exports its `methods`; the rpcd plugin only merges them (`luci.orbyt`, clear-structure D6).
- **The theme** follows the same rule under its own name, Corona: `luci-theme-corona`, its files under `luci-static/corona/` and `themes/corona/`, `menu-corona.js`, `view/corona/sysauth.js`, `luci.themes.Corona`, the catalogue `corona`, so that luci.mk names its translations `luci-i18n-corona-*` with no `LUCI_BASENAME` set by hand (luci-apps D5). Orbyt's mark and name in its header are the firmware's, not the theme's. Its stylesheet is written in parts, `styles/<part>.css`, which the package joins in the order of its `STYLES` into the one file the browser loads: a rule goes in the part of the widget it draws, and one for narrow screens or the reader's settings in `narrow.css` or `preferences.css`, which come last.
