# Code standards

Every repository rule is enforced automatically by `just check`, which runs identically on developer machines and in CI (`check.yml`). `just fmt` applies every formatter and corresponds one-to-one with the formatting checks in `just check`. Both commands run on Linux and on Apple-silicon macOS using `nix develop .#quality`; on NixOS they automatically re-enter `orbyt-test-fhs` so generic Linux Python wheels managed by `uv` execute cleanly.

## Rules and checks

The **Check name** column matches the check identifiers accepted and printed by `scripts/check.sh`.

| Rule | Check name | Formatter |
|---|---|---|
| POSIX shell formatting: tab indentation and indented `case` branches (`.editorconfig`) | `shfmt` | `shfmt -w` |
| POSIX shell static analysis: `shell=sh` with all optional checks except `require-double-brackets` (`.shellcheckrc`) | `shellcheck` | — |
| Nix expression formatting | `nixfmt` | `nixfmt` |
| GitHub Actions workflow validation, including `shellcheck` on inline `run:` blocks | `actionlint` | — |
| GitHub Actions security audit via `zizmor` offline default rules (`.github/zizmor.yml` documents any disabled rule) | `zizmor` | — |
| Text hygiene: UTF-8, LF line endings, final newline, no trailing whitespace, indentation style (`.editorconfig`) | `editorconfig-checker` | — |
| Secret scanning across git history and all tracked or staged files | `gitleaks` | — |
| Forbidden patterns: no piped remote execution or `sed -i` in build scripts; no `jsonfilter`, `jshn`, or `/etc/opkg` in device code; no historical `<change> Dn` or `(Dn)` decision citations outside `openspec/changes/archive/` | `forbidden-patterns` | — |
| Script opening skeleton, 1:1 parity between `scripts/<name>.sh` and `justfile` recipes, `# <func>` comments on shell functions, and procd init-script headers | `skeleton` | — |
| Shell library dependencies: every script and module loads the modules it calls via `use`, and every library function has at least one caller | `modules` | — |
| Top-down function ordering: every helper defined before its first caller across shell scripts and modules and Python tests and harness | `order` | — |
| Repository path integrity: every repository path named in `README.md`, `docs/*.md`, `openspec/specs/`, and `tests/verified-elsewhere.toml` exists | `paths` | — |
| Packet-mark consistency across configuration files and `config/marks.tsv` | `marks` | — |
| Board JSON validation against the board schema (`boards/*.json`) | `board-schema` | — |
| Python formatting (`tests/`) | `ruff-format` | `ruff format` |
| Python static analysis: `select = ["ALL"]`, with documented exclusions in `tests/ruff.toml` | `ruff-check` | — |
| Python strict type checking: all diagnostics treated as errors (`tests/ty.toml`) | `ty` | — |
| Test-harness architecture: strict four-layer downward imports (`tests/tach.toml`) | `tach` | — |
| LuCI JavaScript (`feed/luci`): ESLint recommended rules enforced as errors inside LuCI's module wrapper (`feed/luci/eslint.config.mjs`) | `eslint` | — |
| Device `ucode` compilation with OpenWrt's pinned `ucode` and export verification across local `ucode` modules (Linux only) | `ucode` | — |
| Rust formatting (`crates/`) at the quality environment's `rustfmt` | `rustfmt` | `cargo fmt` |
| Rust static analysis (`crates/Cargo.toml`, `crates/clippy.toml`), including pedantic Clippy lints with `-D warnings` at the workspace MSRV (Linux only) | `clippy` | — |
| Spec-to-test mapping: valid `@spec` markers, one test or `verified-elsewhere.toml` entry per scenario, module directory layout, no unused harness modules | `spec-coverage` | — |
| OpenSpec strict validation across specs, changes, and `openspec/config.yaml` lifecycle rules | `openspec` | — |

Repository-specific checks (`forbidden-patterns`, `skeleton`, `modules`, `order`, `paths`, `board-schema`, and `ucode`) run through the `code-check <name>` entry point, implemented as individual modules under `tests/orbyt_tests/model/checks`.

`repo_files` in `scripts/lib/quality.sh` defines the canonical file set scanned by checks, excluding `patches/` and `docs/upstream/` (upstream diff payloads) as well as `.agents/` and `.claude/` (generated skill directories). `editorconfig-checker` additionally excludes tool-generated lockfiles, and OpenWrt `Makefile` / `*.mk` files leave `indent_style` unset because upstream OpenWrt mixes tabs in recipes with two-space indentation inside `define` blocks.

## Script skeleton

Every executable script under `scripts/` follows a fixed structure:

```sh
#!/bin/sh
# <name>: <one-line purpose>.
# Usage: scripts/<name>.sh [args]
# (optional additional header comments)
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use <module>...   # library modules required beyond core, if any

<argument parsing>
require_linux; tree=$(workdir_tree); ensure_fhs build "$@"   # only the guards needed
<main>
```

- `<name>` matches the filename stem, and line 2 ends with a period.
- Scripts validate arguments (`usage`) before running environment guards, except for the five Linux-only build entry points that fetch or compile sources (`fetch`, `patch`, `config`, `build`, `toolchain-build`), which call `require_linux` first so non-Linux hosts fail immediately even when invoked without arguments (`build/environment`, "Build only on Linux hosts").
- Entry-point scripts under `scripts/` are executable (`0755`). Library modules under `scripts/lib/` are sourced, remain non-executable (`0644`), and open with `# <module>: ...` and `# Usage: ...`.
- Command-substitution exit codes must never be masked (`check-extra-masked-returns`): assign command substitutions to a variable separately before passing or testing the value.
- POSIX `sh` lacks `local`. Functions must avoid clobbering caller variables and run inside `( ... )` subshells whenever state isolation is needed.
- Script constants use `UPPER_SNAKE_CASE` and are defined before argument parsing (such as `CHECKS` in `check.sh` and `FORMATTERS` in `fmt.sh`).

## Shell style

Conventions shared across `scripts/` and `scripts/lib/`:

- **Diagnostics and failure.** Fail with `die <text> [lines]` and log progress with `info <text> [lines]`, both writing to `stderr`. Multi-line details passed as the optional second argument are printed indented beneath the summary line.
- **Output.** Print arbitrary values with `printf '%s\n'`. Reserve `echo` for fixed string literals containing no leading `-` or backslashes.
- **Booleans and external strings.** Internal boolean flags hold `0` or `1` and are tested with `-eq`. External inputs (CLI arguments, environment variables, configuration values) are compared as strings (`=`, `!=`, `case`).
- **Deterministic ordering.** Any list whose order affects output, comparison, or hashing is piped through `LC_ALL=C sort`; companion `awk` scripts likewise run under `LC_ALL=C`.
- **Function headers.** Introduce every shell function with `# <name> [args]: <summary>` directly above its definition.
- **Option parsing.** Loops over value-taking flags verify `[ "$#" -ge 2 ] || usage` before shifting twice (`upstream-bump.sh`); mixed boolean and value flags check argument counts per branch (`release-keys.sh`).
- **Signal cleanup.** Scripts with temporary resources (`scratch_dir`) exit with standard shell signal codes (`129` for `HUP`, `130` for `INT`, `143` for `TERM`) after cleaning up unconditionally.
- **Lint suppressions.** Every `shellcheck disable`, `# noqa`, or `# ty: ignore` directive states its rationale after a second `#` on the same line (or in the preceding comment when line length requires). For consecutive identical directives—such as `START`, `STOP`, and `USE_PROCD` in an init script—document the rationale on the first line.
- **Usage errors.** Invalid invocations call `usage`, which extracts and prints the `# Usage:` header line from the script itself.

## Naming

- **Pipeline stages** use a single verb: `fetch`, `patch`, `config`, `build`, `test`, `check`, `fmt`.
- **Object operations** use `<object>-<verb>`: `image-audit`, `toolchain-build`, `release-sign`, `config-push`, `upstream-bump`.
- **Inspection/check recipes** named after an object alone list or verify it: `boards`, `marks`.
- **Paired operations** use symmetric verbs: `workdir-mount` / `workdir-unmount`, `toolchain-pack` / `toolchain-unpack`, `emulator-pack` / `emulator-unpack`, `check` / `fmt`.
- **Check names match recipes** wherever a standalone recipe exists (`just check marks` runs the same check as `just marks`).
- **1:1 script/recipe parity**: every `scripts/<name>.sh` has a matching `justfile` recipe (and every recipe except `default` invokes `scripts/<name>.sh`), enforced by `skeleton`. Recipes are grouped into `build`, `image`, `test`, `quality`, `release`, `ops`, `ci`, and `workdir`.
- **Environment variables** always carry the `ORBYT_` prefix.

## Shell library modules

Shared shell functions live in `scripts/lib/`, organized by domain. Scripts source `core.sh` by relative path and load additional modules on a single `use` line; library modules declare their own dependencies with `use`, which loads each module once.

| Module | Domain |
|---|---|
| `core` | Repository root (`REPO_DIR`), logging and error helpers (`die`, `info`, `message`, `usage`), module loader (`use`, `loaded_modules`), host/FHS guards (`require_linux`, `require_root`, `ensure_fhs`), build tree lookup (`workdir_tree`), temporary directories (`scratch_dir`), `sha256`, and job parallelism (`build_jobs`) |
| `boards` | Board catalog (`BOARDS_DIR`, `board_ids`, `board_field`, `require_board`) and board table generation for A/B upgrade hooks |
| `tree` | OpenWrt build tree helpers (`require_tree`, `require_sources`, symlink management, write-if-changed files, `sole_path`, `makefile_value`, `config_options`, stale package cleanup, failure log extraction, checkout movement) |
| `kmods` | Detection of selected kernel module packages that produce empty packages because their Kconfig symbols are absent from the built kernel |
| `seeds` | Profile and board seed composition plus LAN address/subnet extraction from `config/system.seed` |
| `cache` | Compiler cache linking, execution statistics, and post-build trimming |
| `toolchain` | Shared toolchain provenance records, drift detection, `require_toolchain` validation, and toolchain stage detection in build logs |
| `timing` | Build stage timing logs and top-duration bottleneck reports |
| `warnings` | GCC UB-indicative warning flags (`UB_WARNINGS`), log extraction, per-package persistence, and `warnings.json` aggregation |
| `upstream` | `upstream.lock` parsing (`LOCK_FILE`), deterministic shallow fetching, and git object-database patch application |
| `manifest` | Build `manifest.json` generation, metadata recording, compiler flag capture, and `SHA256SUMS` verification (`write_checksums`) |
| `audit` | Structured expectation assertions (`audit_expect`) and summary exit handling (`audit_end`) |
| `quality` | Tracked file discovery (`repo_files`, `format_files`), tool filtering (`chosen`), Python test virtualenv setup (`use_tests_venv`), and FHS re-entry (`quality_prelude`) |
| `suites` | System test suite metadata queries (`tests/suites.toml`) |
| `registry` | GHCR attested toolchain OCI artifact pull and push helpers |
| `runs` | Build-triggering path matching derived from `.github/workflows/build.yml` and commit superseding checks |
| `github` | Target GitHub `owner/repo` resolution from CI environment or local git remote |

- **Pass the build tree explicitly.** Call `tree=$(workdir_tree)` in the entry script and pass `"${tree}"` as the first argument to every tree-operating helper. Globals are restricted to `REPO_DIR` and read-only module constants derived from it.
- **Guard module sourcing.** Every library module starts with `: "${REPO_DIR:?load scripts/lib/core.sh first}"` immediately after its header comments and before `use`.
- **Extract multi-line `awk` programs.** `awk` scripts longer than ten lines live in standalone `.awk` files alongside their module (`ub-warnings.awk`, `image-logs.awk`, `merge-seeds.awk`, `stale-packages.awk`, `empty-kmods.awk`) so functions run `awk -f` and unit tests can exercise them directly.
- **Enforce module hygiene.** `code-check modules` rejects calls to functions from unloaded modules as well as dead library functions with no callers. `scripts/toolchain-key.sh` hashes the exact transitive modules loaded by toolchain build scripts.

## First-boot defaults

`uci-defaults` scripts run on a slot's first boot—including after a config-preserving upgrade—so image defaults must never overwrite an administrator's existing settings:

- **Base image defaults** for upstream packages live in `files/etc/uci-defaults/90-orbyt-defaults`: one function per subsystem, a single UCI commit, and a completion marker at `/etc/orbyt-defaults` preserved across upgrades via `keep.d`. If `/etc/orbyt-defaults` already exists, the script exits without modifying preserved configuration.
- **Defaults introduced in later releases** use a new higher-numbered script with its own `keep.d`-preserved marker so upgraded routers apply the new default once, while `90-orbyt-defaults` also sets it for fresh installations.
- **Orbyt feed packages** ship package-scoped defaults (`80-orbyt-data`, `82-orbyt-sync`, `83-orbyt-proxy`) that populate only missing UCI sections or options without a marker file.

Defaults never edit another package's installed files in place; behavior that upstream packages do not expose through UCI is modified via a formal package patch.

## Device code

Code running on the router—POSIX `sh` under BusyBox, `ucode` scripts and modules, and `procd` init scripts—follows uniform rules:

- **Consistent error exits.** Shell commands fail via `die` and `ucode` programs fail via `fail(message)`, each printing the program name and message to `stderr` and exiting with status `1`.
- **Structured data in `ucode`.** JSON files, manifests, UCI trees, and `ubus` payloads are handled exclusively in `ucode`—never with `jsonfilter`, `jshn`, or `/etc/opkg` (`forbidden-patterns`).
- **Strict `ucode` style.** Every `ucode` program and module begins with `'use strict';` after its header comment (except metric collector fragments evaluated inside the exporter's scope). Constants, paths, patterns, and limits use `UPPER_SNAKE_CASE` with `const`; mutable bindings use `let`; strings use single quotes and arrays include inner spaces (`[ 'reboot' ]`) matching upstream LuCI conventions. Precede every function with `// name(args): summary.`
- **Init-script headers.** Line 2 states `# <name>: <purpose>.`, followed within lines 1–11 by `START`, optional `STOP`, and `USE_PROCD` in that exact order. `rpcd`'s service listing scans only the first 11 lines and omits runtime status if `USE_PROCD` appears later.
- **Package release bumps.** Any change to a feed package's installed files increments `PKG_RELEASE` by `1` in that package's `Makefile` so installed package versions reflect exact file contents (LuCI packages derive their version automatically via `luci.mk`).

## Test harness layers

`tests/orbyt_tests` is structured into four strict layers from bottom to top, enforced by `tach` via `tests/tach.toml` (including `TYPE_CHECKING` imports). Layering violations are resolved by moving code to the appropriate layer, never by adding `tach.toml` exceptions.

| Layer | Responsibility | Placement criterion |
|---|---|---|
| `model` | Repository files, build/release artifacts, schemas (`data`, `outputs`), OpenSpec parsing and coverage, static checks, patches, polling helpers, and release keys | Spawns no sandbox process or emulator and touches no router |
| `sandbox` | Emulated surrounding network: Linux network namespaces, PPPoE ISP, local CA, DNS/HTTP/ACME/Cloudflare/Release stand-ins, and OCI container registry | Builds or runs host-side network peers around the router |
| `device` | QEMU lifecycle and router interaction: SSH/serial execution, A/B slot inspection, disk hotplug, UBSan trap decoding, and trust-anchor injection | Interacts directly with QEMU or the router OS |
| `services` | Online service workflows: datapath probes, proxy backends, VPN peers, containers, SMB, `config-push`, `orbyt-sync`, and upgrade drills | Requires the router booted and online in the sandbox |

`orbyt_tests` exports only the `spec` decorator at its top level. Test modules under `tests/<domain>/` sit above the harness and may import from any layer. Operations that mutate router state belong in `device` even when consuming artifacts from lower layers (for example, `device/trust.py` installing `sandbox` CA certificates on the router).

Pytest markers declare external prerequisites so suites deselect inapplicable tests cleanly instead of skipping at runtime: `build_tree` for tests reading `$ORBYT_WORKDIR/openwrt`, `test_environment` for tests requiring `orbyt-test-fhs` or namespace privileges, and `emulation` (applied automatically by the marker plugin when fixtures consume QEMU build artifacts). `just unit-test` runs pure unit tests requiring none of the three.

Condition waits use `model.poll.until`, which retries a probe until it returns a truthy value (`None`, `False`, `0`, `""`, and empty collections all mean "not yet"). Stability assertions over an interval use `model.poll.holds`, which fails immediately if the probe ever returns a falsy value. Bare `time.sleep` calls are reserved strictly for deliberate pacing or measurement windows, never for awaiting asynchronous state transitions.

Common router primitives live once on `Router` and `device` helpers: `Router.instances` and `Router.pids` (procd state), `Router.uci` (atomic UCI batch commit with rollback on error), `Router.listed` (file permissions and ownership), `Router.log` (filtered syslog lines), `device.arguments.command_lines` (process `argv` inspection), and `device.paths.scratch`. Domain helpers in `services` add only service-specific configuration templates and readiness probes.

All Python text I/O and text subprocesses pass `encoding="utf-8"` explicitly (never bare `text=True`). `use_tests_venv` exports `PYTHONWARNDEFAULTENCODING=1` and `tests/pytest.toml` promotes `EncodingWarning` to a test failure across project modules.

## What goes in a file

Each file covers one cohesive subject identified by its filename and opening comment or docstring. Files are split when responsibilities diverge, not to satisfy arbitrary line-count targets:

- **Multi-topic modules split into same-named directories**: `mdns.rs` alongside `mdns/`, `push/services.uc` alongside `push/services/`, and `test_<capability>.py` becoming `<capability>/test_<topic>.py`.
- **Parallel implementations mirror filenames and structure**: `honk/` and `sing_box/` in `orbyt-proxy` both organize `node`, `group`, `dns`, and `route`; `mdns/` and `wsd/` in `orbyt-discovery` both separate wire `read`/`write`, `responder`, and event loop.
- **Shared dependencies live below consumers**, never inside one peer module imported laterally by another.

| Area | Organization |
|---|---|
| `.github/workflows` | One workflow per trigger plus reusable stage workflows (`host.yml`, `firmware.yml`, `system-test.yml`); shared step sequences live in `.github/actions/` ([ci.md](ci.md)) |
| `nix/` | One toolset or package derivation per file, composed into devShells and packages by `flake.nix` |
| `scripts/` | Sequential step functions per script; shared logic in `scripts/lib/`; companion on-device payloads in `scripts/<script>.d/` (`config-push.d/`) |
| `tests/<domain>` | Either `test_<capability>.py` or `<capability>/test_<topic>.py` with shared capability fixtures in `<capability>/conftest.py`; assigned to CI suites in `tests/suites.toml` |
| `feed/luci` | One view per page, one `ucode` backend module per page in multi-page apps, one per subject on both sides of a page with several (`node` and the relays in `luci-app-tailscale`), and modular widget stylesheets under `styles/` |

## Order and naming in a module

Every shell script, shell library module, Python harness module, and Python test module reads top-down:

1. module purpose (header comment or module docstring);
2. dependencies (`use` line or `import` statements);
3. module-level constants;
4. functions and classes, with every helper defined before its first caller (enforced by `code-check order`).

Because Python tests run on free-threaded CPython `3.15t` without the GIL, module-level constants in `tests/` must be immutable: `frozendict` for mappings, `frozenset` for sets, `tuple` for sequences, and `@dataclass(frozen=True, slots=True)` for data records (omitting `frozen=True` only when a test state accumulator mutates fields intentionally).

Paired operations share symmetric names and adjacent placement (`toolchain-pack` / `toolchain-unpack`, `workdir-mount` / `workdir-unmount`, `read_json` / `write_json`, `trust_ca` / `trust_keys`). Superseded functions and files are deleted in the same change without compatibility shims.

## Rust daemons

Orbyt's custom daemons live in a single Cargo workspace under `crates/`: one binary crate per daemon (`orbyt-discovery`, `orbyt-proxy`, `orbyt-terminal`) plus the shared `orbyt-daemon` library crate providing CLI lifecycle (`Daemon`), syslog/stderr logging, signal handling, error reporting, timers, randomness, and Base64 decoding.

All crates target Rust 2024 edition with `unsafe_code = "forbid"`, pedantic Clippy lints (`-D warnings`), zero `unwrap` / `expect` / `panic!` / direct indexing outside tests, typed `thiserror` error enums, `lexopt` argument parsing, and single-threaded async I/O on `compio` (`io_uring` with `epoll` fallback). `nix/quality-tools.nix` pins the workspace MSRV checked by `just check`, while OpenWrt builds target binaries from the same locked `crates/Cargo.lock` via `feed/utils/orbyt-daemons`. `docs/supply-chain/orbyt-daemons.md` audits every crate in `Cargo.lock`, and `just unit-test` verifies lockfile parity and runs all Cargo unit tests before pytest.

Protocol framing and state machines (`mdns/records.rs`, `wsd/soap/`, proxy model merging and backend rendering, terminal flow-control state) are pure functions independent of sockets and wall clocks so unit tests exercise them deterministically.

## LuCI apps

Orbyt's custom web pages follow upstream LuCI package conventions (`firmware/web-pages`):

- **One package per driven subsystem (`feed/luci/luci-app-<software>`)**: `luci-app-orbyt` groups Orbyt's native management utilities (boot slots, release updates, data disk, containers, web terminal); `luci-app-orbyt-proxy` drives the unified proxy engine across both backends; `luci-app-einat` and `luci-app-tailscale` drive their respective services.
- **Consistent internal naming**: `menu.d/luci-app-<software>.json`, `acl.d/luci-app-<software>.json`, `rpcd` plugin `luci.<software>`, views under `view/<software>/`, translations in `po/templates/<software>.pot` and `po/zh_Hans/<software>.po`. Single-page apps register at `admin/<section>/<software>` with view `<software>/<software>`.
- **Title-cased menu labels**: menu titles begin with a capital letter across both Orbyt and upstream feed apps (such as `Tailscale`, `QoS`, `Proxy`).
- **Strict app isolation via `luci-lib-page`**: LuCI apps never import another app's JS module, `rpcd` object, or ACL grant. Shared UI primitives (`page.js`), layout rules (`page.css`), and `rpcd` process helpers (`luci.page` in `page.uc`) live in `luci-lib-page`. What a page's backend shares with the service it drives lives in that service's package, under `ucode/<software>/` (`tailscale.derp` in `orbyt-tailscale`).
- **Uniform page hierarchy**: each view renders a top-level status `summary` sentence with global actions, followed by managed entities (`cards` or `table`) with per-entity actions, followed by configuration `settings`, with tool output folded inside a collapsible `log`.
- **Theme-agnostic layout**: views declare `"css": "page.css"` in their menu entry (except `terminal`, which loads `xterm.js`'s cell stylesheet) and emit zero inline styles aside from progress-bar widths. `page.css` specifies layout only and consumes color custom properties defined by both stock Bootstrap and Corona.
- **Structured inline items**: paired status tokens use `page.line()` and key-value lists use `ui.itemlist()`, preventing awkward mid-pair line wraps.
- **Uniform error contract**: mutating backend methods return `{ ok: true }` or `{ error, output }`. Views declare operations through `page.operations()`, which renders localized error dialogs and command output automatically.
- **Non-blocking `rpcd` execution**: `rpcd` processes calls serially, so plugins wrap handlers with `served()` from `luci.page` to fork per-request worker processes and use `detached()` for operations that can outlast `rpcd`'s 30-second RPC timeout. Views render their shell synchronously in `render()` and populate live data via `page.follow()`.
- **Direct daemon `ubus` objects**: stateful streaming services such as `orbyt-terminal` expose dedicated `orbyt.<daemon>` `ubus` objects declared alongside `luci.orbyt` in the app's ACL grant.
- **Translation catalogues**: `.pot` templates are extracted with LuCI's `build/i18n-scan.pl` and merged into `po/zh_Hans/*.po` via `msgmerge --no-wrap -N`, keeping shared terminology identical across packages.
- **Per-page backend modules**: multi-page apps place each page's `rpcd` methods in `ucode/<software>/<page>.uc` (installed as `luci.<software>.<page>`) and merge `methods` in the top-level `rpcd` plugin.
- **Corona theme (`luci-theme-corona`)**: assets live under `luci-static/corona/` and `themes/corona/`, paired with `menu-corona.js`, `view/corona/sysauth.js`, and translation catalogue `corona`. Modular stylesheets under `styles/<part>.css` concatenate in `Makefile` `STYLES` order into a single served CSS file, ending with `narrow.css` and `preferences.css`.
