# Design

## Context

See `proposal.md` for motivation and scope. All changes apply directly to the single repository tree while preserving every hardware, protocol, CLI, `ubus`, UCI, and OpenSpec scenario contract verified by `just check`, `just unit-test`, and the emulator test suites. Archived OpenSpec history under `openspec/changes/archive/` remains immutable historical record.

## Goals / Non-Goals

**Goals:**
- Eliminate evolutionary `<change> Dn` patch scars, deleted test-release references, and dated diary commentary across all live files, and enforce that standard automatically in `just check`.
- Consolidate fragmented upstream patches into a subsystem-ordered, contiguously numbered `0001..00NN` series whose applied tree matches the pinned `upstream.lock` baseline (plus intentional defect fixes).
- Fix `spec-coverage` delta handling so `MODIFIED` requirements supersede archived scenarios cleanly.
- Fix latent defects across Rust daemons, device feed packages, LuCI backends and views, Corona theme stylesheets, host shell tooling, and the free-threaded Python `3.15t` test harness.

**Non-Goals:**
- Rewriting or modifying archived change records under `openspec/changes/archive/`.
- Adding new third-party Python or Rust dependencies unless required to fix a verified defect.
- Bumping `upstream.lock` commits outside the weekly automated bump workflow.

## Decisions

### D1. Enforce zero historical decision citations outside the archive

`openspec/config.yaml` drops the rule instructing code, comments, and documents to cite `<change> Dn`, replacing it with an explicit prohibition outside `openspec/changes/archive/`. `tests/orbyt_tests/model/checks/forbidden.py` adds a repository-wide rule scanning non-archived tracked files (including multiline-wrapped comment citations) for hyphenated `<change> Dn` references and bare parenthesized `(Dn)` citations while permitting internal `### Dn.` and `(design Dn)` headings inside active changes under `openspec/changes/` and avoiding false positives on 3-digit lint codes (`D203`, `D401`), hex literals, and lockfile hashes.

Alternative considered: cleaning files once without an automated check would allow evolutionary citations to return in future changes.

### D2. Consolidate upstream patch series with contiguous subsystem numbering

Every directory under `patches/{openwrt,packages,luci,pebble,qemu}/` is reordered by subsystem and renumbered contiguously `0001..00NN` with zero gaps, retiring the former gap-preserving rule in `docs/patches.md`. Incremental multi-patch chains targeting the same fault and fragmented project-only (`Inappropriate`) patches are squashed into unified commits, while `Pending` and `Submitted` patches remain atomic ("one fault per patch") in upstream-submittable `git format-patch` and `quilt refresh` form. Equivalence is verified by applying the consolidated series onto clean `upstream.lock` commits and diffing against the pre-consolidation patched trees. `orbyt_tests.model.patches` and `tests/build/test_upstream_pinning.py` enforce contiguous numbering.

Alternative considered: leaving numbering gaps avoided path churn in docs and tests, but obscured subsystem structure and accumulated multi-patch fixup chains over time.

### D3. Supersede archived requirements on active OpenSpec deltas

`tests/orbyt_tests/model/specs.py` (`load_scenarios`) parses `MODIFIED` (and synced `ADDED`) requirement names from active deltas under `openspec/changes/*/specs/` and supersedes the matching archived requirement scenarios from `openspec/specs/` rather than emitting both copies. This prevents duplicate-scenario errors in `spec-coverage` when a `MODIFIED` requirement adds, renames, or removes scenarios, and allows `openspec/config.yaml` to retire its scenario-retention workaround rule.

Alternative considered: keeping the workaround forced authors to use artificial `REMOVED` + `ADDED` renames whenever a scenario moved or changed.

### D4. Harden Rust daemons, device feed packages, and host scripts

- **Rust daemons (`crates/`)**: align all four crates (`orbyt-daemon`, `orbyt-discovery`, `orbyt-proxy`, `orbyt-terminal`) with Rust 2024, `compio` async cancellation safety, `unsafe_code = "forbid"`, and pedantic Clippy lints, tightening DNS/WS-Discovery framing, proxy share-link and HTTP response parsing, concurrent update/reload locking, and `ubus` blob alignment checks.
- **Device feed and base files (`feed/`, `files/`, `uboot/`, `config/`, `boards/`)**: audit busybox `sh` scripts, preinit/upgrade hooks, procd init scripts (`START`, optional `STOP`, `USE_PROCD` within lines 1–11), `ucode` modules (`'use strict';`, explicit null checks), and packet-mark consistency with `config/marks.tsv`; increment `PKG_RELEASE` on every modified feed package.
- **Host scripts, Nix, and CI (`scripts/`, `justfile`, `.github/`, `nix/`, `flake.nix`)**: harden argument validation ordering, subshell variable isolation, signal exit codes (`129`/`130`/`143`), `LC_ALL=C` deterministic sorting, `config-push` rollback atomicity, and least-privilege SHA-pinned GitHub Actions workflows while preserving 1:1 `skeleton`, `modules`, and top-down `order` invariants.

### D5. Harden LuCI backends, frontend views, and Corona theme accessibility

- **LuCI `ucode` backends (`feed/luci/`)**: shell-quote detached tags in `luci-lib-page/ucode/page.uc`, collect socket descriptors before closing in `leave_rpcd()` so `glob()` directory descriptors are never closed prematurely, canonicalize `request.args` key order in `beside()` and return `rpcd` errors instead of calling `die()`, escape POSIX BRE metacharacters in `logged()`, and add null/pattern guards across `disk.uc`, `pods.uc`, `releases.uc`, and `luci.tailscale`.
- **Frontend views and translations**: clamp `page.meter(used, total)` safely for `total <= 0`, filter `null`/`undefined` in `page.line(parts)`, link `page.field` labels, harden `terminal.js` SSE parsing and Promise rejection handling, fix `orbyt-proxy.js` unfetched-timestamp formatting, and complete all `.pot`/`.po` Simplified Chinese strings (including `Logging in…` in `luci-theme-corona`).
- **Corona theme (`luci-theme-corona/styles/`)**: preserve the emerald/slate light and dark palette and zero external network dependencies while meeting WCAG AA contrast on light surfaces, eliminating duplicate radio/checkbox `:focus-visible` rings, and replacing SVG SMIL spinner animation with CSS `@keyframes` so `prefers-reduced-motion: reduce` pauses all motion.

### D6. Modernize Python test-harness concurrency and repository prose

All modules under `tests/` adopt immutable module-level constants (`frozendict`, `frozenset`, `tuple`), frozen `slots=True` dataclasses, explicit `encoding="utf-8"` text I/O, thread-safe sandbox servers under free-threaded CPython `3.15t` (with the GIL verified disabled), and `model.poll.until`/`holds` in place of condition-waiting sleeps. `README.md`, `docs/*.md`, `docs/supply-chain/*.md`, `openspec/changes/release-provenance/`, and `openspec/specs/*/*/spec.md` are rewritten in crisp, direct systems-engineering English, keeping every requirement within OpenSpec's 500-character limit and every referenced repository path verified by `code-check paths`.

## Risks / Trade-offs

- **Cross-reference drift after patch renumbering** → Update every patch number and path across `docs/`, `files/`, and `tests/` from a single verified `old -> new` mapping table and enforce existence with `code-check paths` and `pytest build/test_upstream_pinning.py`.
- **OpenSpec 500-character requirement limit** → Validate all 42 main specs and active change deltas with `openspec validate --all --strict --no-interactive`.
- **LuCI selector coverage regression** → Preserve every stock-theme class mapping required by `tests/firmware/test_web_theme.py` and `tests/firmware/web-theme-exceptions.toml`.
