# Tasks

## 1. Historical decision citation ban and OpenSpec delta superseding (design D1, D3)

- [x] 1.1 Update `openspec/config.yaml` to forbid `<change> Dn` and `(Dn)` citations outside `openspec/changes/archive/` and retire the obsolete `MODIFIED` scenario-retention workaround rule.
- [x] 1.2 Extend `tests/orbyt_tests/model/checks/forbidden.py` to reject single-line and multiline-wrapped `<change> Dn` and bare `(Dn)` citations outside `openspec/changes/archive/`, and add `@spec("quality/code-standards", "All static checks pass", "Historical design citation outside the archive")` in `tests/quality/test_code_standards.py`.
- [x] 1.3 Fix `tests/orbyt_tests/model/specs.py` (`load_scenarios`) so active `MODIFIED` (and synced `ADDED`) delta requirements supersede archived scenarios, with unit tests in `tests/unit/test_specs.py`.
- [x] 1.4 Clean `openspec/changes/release-provenance/` to remove deleted test-release references and external `<change> Dn` citations.

  Verify: `just check forbidden-patterns`, `just check openspec`, `just check spec-coverage`, and `pytest unit/test_specs.py quality/test_code_standards.py` pass.

## 2. Upstream patch consolidation and contiguous renumbering (design D2)

- [x] 2.1 Consolidate multi-patch chains and project-only patches across `patches/{openwrt,packages,luci,pebble,qemu}/`, keep `Pending` and `Submitted` patches atomic in upstream-submittable format, order by subsystem, and renumber contiguously `0001..00NN` with zero gaps.
- [x] 2.2 Verify applied source-tree equivalence against clean `upstream.lock` commits for `openwrt`, `packages`, and `luci`.
- [x] 2.3 Rewrite `docs/patches.md` with contiguous subsystem-ordered sections and timeless technical write-ups, and update all patch path and number references across `files/`, `docs/`, and `tests/`.
- [x] 2.4 Enforce contiguous `0001..00NN` series numbering in `tests/orbyt_tests/model/patches.py` and cover `@spec("build/upstream-pinning", "Ordered patches, stop on failure", "Contiguous patch numbering")` in `tests/build/test_upstream_pinning.py`.

  Verify: `pytest unit/test_patches.py build/test_upstream_pinning.py` and `just check paths` pass.

## 3. Rust daemons, device feed packages, and host scripts (design D4)

- [x] 3.1 Audit and harden `crates/` (`orbyt-daemon`, `orbyt-discovery`, `orbyt-proxy`, `orbyt-terminal`) under Rust 2024, `compio`, and pedantic Clippy lints, removing all historical decision citations from code and `docs/supply-chain/orbyt-daemons.md`.
- [x] 3.2 Audit and harden `feed/{utils,net,devel,boot}/`, `files/`, `config/`, `uboot/`, and `boards/` for shell quoting, procd init-script headers, `ucode` strictness, and packet-mark consistency, bumping `PKG_RELEASE` on every modified package.
- [x] 3.3 Audit and harden `scripts/`, `justfile`, `.github/`, `nix/`, `flake.nix`, and dot-config files for POSIX `sh` subshell isolation, signal exit codes, `config-push` rollback atomicity, and least-privilege workflow definitions.

  Verify: `cargo test --manifest-path crates/Cargo.toml --locked`, `just check clippy rustfmt shfmt shellcheck nixfmt actionlint zizmor marks skeleton modules order board-schema ucode`, and `pytest unit/test_config_push.py unit/test_push_templates.py unit/test_github_audit.py unit/test_ci_caches.py` pass.

## 4. LuCI backends, frontend views, and Corona theme (design D5)

- [x] 4.1 Harden `feed/luci/` `ucode` backends (`luci-lib-page/ucode/page.uc`, `ucode/orbyt/*.uc`, `luci.tailscale`) for shell quoting, safe post-`glob()` descriptor closing in `leave_rpcd()`, canonical `request.args` deduplication and graceful error responses in `beside()`, and POSIX BRE escaping in `logged()`.
- [x] 4.2 Fix `page.js` `meter()` clamping, `line()` null filtering, label associations, `terminal.js` SSE and Promise rejection handling, `orbyt-proxy.js` unfetched-timestamp formatting, and Simplified Chinese `.pot`/`.po` catalogues across all LuCI packages.
- [x] 4.3 Polish `luci-theme-corona/styles/*.css` and `page.css` for WCAG AA light-mode contrast, single `:focus-visible` control rings, and CSS `@keyframes` spinners honoring `prefers-reduced-motion`.

  Verify: `eslint --max-warnings 0 feed/luci` and `just check ucode` pass.

## 5. Python test harness and specifications/documentation prose (design D6)

- [x] 5.1 Audit `tests/` for free-threaded CPython `3.15t` thread safety, immutable module-level constants, frozen `slots=True` dataclasses, explicit `encoding="utf-8"` text I/O, and `poll.until`/`poll.holds` condition polling, removing all historical decision citations.
- [x] 5.2 Synchronize `clean-slate-polish` spec deltas into `openspec/specs/` and rewrite `README.md`, `docs/*.md`, `docs/supply-chain/{honk,rkbin}.md`, and `openspec/specs/*/*/spec.md` in crisp, modern systems-engineering English.

  Verify: `just check`, `just unit-test`, and `uv run --directory tests --locked spec-coverage --change clean-slate-polish --summary` pass with zero errors, zero skips, and zero `MISSING` scenarios.

## 6. Verification

- [x] 6.1 Pass CI on the pull request branch across `check` and every system-test suite on both boards, and record the passing workflow run number (PR #90: `check` run `#52315106553`, `build` run `#52315106564`).

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
