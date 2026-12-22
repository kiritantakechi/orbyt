# Proposal

## Why

On 2026-12-21 the maintainer asked for the whole project to read as if it were written for the first time, with as little old debt and compatibility left as possible ("尽可能不留旧债务和兼容，像第一次写一样，打磨一遍。"), and pointed out that nothing is released yet, so any breaking change is fine ("我们不是还没有发布吗，你随便破坏性更改都可以。").

Three months of changes landed on test builds, and each carried its predecessors along: twelve first-boot scripts, one for each change that brought defaults, seven with a marker of their own so that an upgrade took them once; code that repairs what an earlier build left on a router, in the slots' tools, the release sync, the configuration push and config-init; a column of `upstream.lock` for a kind of source that is gone; and documents that tell their own history: a log of some 180 CI runs, a migration from a disk layout no release had, sizes before and after each change. No router outside this project's tests ever ran those builds. The first release is the baseline: what it holds needs no way to get there.

## What Changes

- **BREAKING: the image's defaults are one script and one marker** (`90-orbyt-defaults`, `/etc/orbyt-defaults`), in place of twelve scripts and seven markers, with one keep.d list in place of eight. A fresh install has the same configuration as before. A router that ran an earlier build has no such marker: install it afresh.
- **BREAKING: nothing repairs an earlier build's state**: a crontab line without its log, a repository's leftover directory, a Tailscale login of an older push, a manifest without a release's stamp, an X25519-only age key, a U-Boot environment that the bootloader does not name.
- **The lock's sources all move with the weekly bump**: the `bump` column and the bump's `--source` go, `reviewed` with them.
- **Documents say what is**: `docs/ci.md` has the durations of a run in place of the log of runs, and a change records its run in its own tasks; `docs/install.md` replaces the migration from the single-slot image; `docs/undefined-behavior.md` lists the traps found and their patches in place of the runs; `docs/optimization.md` has the current sizes; `docs/validation/` goes.
- **LuCI's traffic collector reads a load record's time without a misaligned access** (luci patch 0010), which the weekly UBSan run of 2026-12-19 trapped on.
- **The proxy's page shows the engine's messages apart from the backend's**: sing-box logs every connection, and among its lines the engine's were lost.
- **The upgrade's tests in two suites, with one limit for the check of an image**: `upgrade` had outgrown its job's 150 minutes.
- Archived, as implemented and verified: proxy-page and code-consistency.

## Capabilities

### New Capabilities

- `firmware/ab-slots`: what each slot keeps of its own, what an upgrade carries over to the new one, and how an administrator switches between them. Four requirements of `firmware/ab-upgrade`; a preserved configuration also keeps the defaults it has taken as the administrator left them.

### Modified Capabilities

- `services/dynamic-dns`, `services/certificates`, `services/cloudflare-tunnel`, `network/port-mapping`, `network/dns`, `firmware/web-theme`: a fresh install's defaults, without the upgrades that bring a feature.
- `firmware/ab-upgrade`: how an upgrade checks an image, writes the other slot and tries it; the rest is `firmware/ab-slots`.
- `ops/config-push`: config-init refuses a key file without a post-quantum key.
- `release/device-sync`: the page, and a daily sync whose time an upgrade keeps, as two requirements.
- `release/upstream-bump`: every source of the lock moves weekly.

## Impact

- `files/etc/uci-defaults`, `files/lib/upgrade/keep.d`; `feed/utils/orbyt-ab`, `orbyt-sync` and `orbyt-daemons`, each up one release; `feed/luci/luci-app-orbyt-proxy` and its catalogue; `feed/luci/luci-app-orbyt` and `luci-theme-corona` (comments).
- `patches/openwrt/0050`, without its hook for an earlier build's configuration copy; `patches/luci/0010` (new).
- `scripts/config-init.sh`, `config-push.d/device.uc`, `upstream-bump.sh`, `pin-audit.sh`, `lib/upstream.sh`; `upstream.lock`; `flake.nix` (erofs-utils from the stable nixpkgs, which has caught up).
- `.github/workflows/build.yml`: the suite `slots`.
- `docs/`, `README.md`, `openspec/config.yaml`; the tests of each capability above, `tests/verified-elsewhere.toml`.
- CI: the full build, every suite on both boards. No input of the toolchain's cache key moves.
- A router on an earlier build is installed afresh with the factory image, or upgraded without its configuration (`sysupgrade -n`), and gets its configuration from a push.
