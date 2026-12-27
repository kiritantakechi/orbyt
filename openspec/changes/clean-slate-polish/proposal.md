# Proposal

## Why

Across nearly a hundred incremental OpenSpec changes, the repository accumulated historical `<change> Dn` decision citations, dated diary-style notes, gap-ridden upstream patch series, an OpenSpec delta parser limitation on `MODIFIED` requirements, and edge-case defects across LuCI backends, device scripts, host tooling, Rust daemons, and the Python test harness. Consolidating these layers now makes the entire repository read and operate as a single, cohesive clean-slate design ahead of its baseline stable release.

## What Changes

- **Ban historical decision citations**: extend `code-check forbidden-patterns` to reject `<change> Dn` and bare `(Dn)` citations outside `openspec/changes/archive/`, update `openspec/config.yaml` and `docs/conventions.md`, and purge historical patch scars, deleted test-release shims, and dated changelog commentary across the repository.
- **Consolidate and renumber upstream patch series**: merge fragmented project-only and multi-patch chains while keeping upstream-bound fixes atomic, order patches by subsystem, renumber every `patches/<repo>/` directory contiguously from `0001` with zero gaps, and rewrite `docs/patches.md` with timeless, reproducible verification write-ups.
- **Fix `MODIFIED` requirement superseding in `spec-coverage`**: update `tests/orbyt_tests/model/specs.py` so active `MODIFIED` (and synced `ADDED`) requirements supersede archived scenarios instead of duplicating them, removing the obsolete `openspec/config.yaml` workaround.
- **Harden firmware, web UI, daemons, scripts, and tests**:
  - audit and harden `crates/` (`orbyt-daemon`, `orbyt-discovery`, `orbyt-proxy`, `orbyt-terminal`) under Rust 2024 and strict pedantic Clippy lints;
  - fix shell quoting, signal handling, init-script headers, and `ucode` strictness across `feed/`, `files/`, `uboot/`, and `scripts/`, bumping `PKG_RELEASE` on every modified feed package;
  - fix `luci-lib-page` shell quoting, `leave_rpcd()` descriptor closing, `beside()` argument canonicalization, `logged()` POSIX BRE escaping, `page.js` `meter()`/`line()` guards, SSE and Promise handling, Simplified Chinese catalogues, and Corona theme WCAG AA contrast, focus rings, and `prefers-reduced-motion` compliance;
  - audit `tests/` for free-threaded Python `3.15t` thread safety, immutable module constants, and `poll.until`/`poll.holds` discipline.
- **Modernize documentation and specifications**: rewrite `README.md`, `docs/*.md`, `docs/supply-chain/*.md`, `openspec/changes/release-provenance/*`, and `openspec/specs/*/*/spec.md` in direct, modern systems-engineering English.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality/code-standards`: require `forbidden-patterns` to reject historical `<change> Dn` decision citations outside `openspec/changes/archive/`.
- `build/upstream-pinning`: require every upstream patch series to be numbered contiguously from `0001` with no gaps.

## Impact

- Firmware and daemons: `crates/`, `feed/`, `files/`, `config/`, `uboot/`, `boards/`.
- Patches and build tooling: `patches/{openwrt,packages,luci,pebble,qemu}/`, `scripts/`, `justfile`, `.github/`, `nix/`, `flake.nix`, `.editorconfig`.
- Tests, specs, and documentation: `tests/`, `openspec/config.yaml`, `openspec/specs/`, `openspec/changes/release-provenance/`, `openspec/changes/clean-slate-polish/`, `README.md`, `docs/`.
- CI: touching code, patches, scripts, workflows, and test-read documentation triggers both `check.yml` (`just check` and `just unit-test`) and the full `build.yml` host, firmware, and system-test pipeline on both boards.
