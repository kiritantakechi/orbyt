# Proposal

## Why

The maintainer asked on 2026-12-22 for the whole repository to be refactored after first-release-baseline had cleared what served earlier builds: "嗯，尽可能打磨重构吧，代码美观对称通用现代。" (polish and refactor as far as it goes; beautiful, symmetric, general, modern code).

Reading all of it found the code sound and one habit to repair: parts that belong together were written once for each place that needed them. Three of the four LuCI apps each defined the same labels, tables, buttons and dialogs, and all four the same helpers of their backends; honk's and sing-box's init scripts were one service written twice; config-push had a branch for each service in each of its steps; the scripts repeated their usage lines, their checks of the build tree and their audits' bookkeeping; `orbyt-proxy` spelled its words, checks and errors in several ways; and two web UIs described the same pnpm. A change to such a part had to find every copy, and a reader had to compare them to learn that they say the same.

## What Changes

- **The LuCI apps share a library**, `luci-lib-page`, as LuCI's own apps share `luci-lib-*`: the module `page` for the views and the ucode module `luci.page` for the rpcd backends. The apps stay one for each software, and none uses another.
- **An operation of a page fails one way**: the page names the failure and shows what the command said, whatever failed: the command, the call or rpcd. Before, each view handled an answer that named a failure and a call that was refused apart.
- **The proxy's backends share their service**: rendering, checking, the lock, the data directory, reload and the data disk's moves are one shell library's; each init script holds what is its backend's own.
- **config-push's router side has one table of services**: each names its paths and how it is written, reloaded and checked, and one `apply` runs any of them.
- **The scripts say each thing once**: a script's usage is its header's; the build tree, the toolchain, the manifests and the audits have one function for each question. The comments on toolchains without a record, which first-release-baseline left in the toolchain's scripts, go with it.
- **The repository's own checks are one command**, `code-check`, with a module for each.
- **`orbyt-proxy` builds, checks and names things one way**: the configurations it renders stay the same, byte for byte.
- **doona and sing-box-dashboard share their pnpm rules**, `feed/devel/pnpm.mk`.
- `orbyt-terminal` selects uhttpd, which its dependency only expects: kconfig reported a recursive dependency at every `defconfig`.

What a router does and keeps stays as it is.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/web-pages`: the apps' shared library, its catalogue, and how a page shows an operation that failed.

## Impact

- `feed/luci/luci-lib-page`, new; the four `feed/luci/luci-app-*` and their catalogues.
- `feed/net/honk`, `feed/net/sing-box`, `feed/net/doona`, `feed/net/sing-box-dashboard`, `feed/utils/orbyt-daemons`, `feed/devel/pnpm.mk`; the other `feed/utils` packages for the path in a shellcheck directive: each moves up a release.
- `crates/orbyt-proxy`, `crates/clippy.toml`.
- `scripts/`, every script and most library modules, with the new module `audit`; `scripts/config-push.d/device.uc`.
- `tests/orbyt_tests/model/checks/` in place of `lib_check.py`, `order_check.py` and `ucode_check.py`; `tests/firmware/test_web_pages.py`, `tests/unit/test_lib.py`, `tests/build/test_boards.py`.
- `docs/conventions.md`, `tests/verified-elsewhere.toml`.
- The toolchain's key moves, as its scripts and their modules do, so CI builds the host stage anew, two and a half to three and a half hours: on the branch, and on `main`, which cannot read a branch's caches and publishes the archive.
