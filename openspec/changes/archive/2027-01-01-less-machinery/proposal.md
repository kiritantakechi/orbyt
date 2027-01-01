# Proposal

## Why

A check of the whole repository for what is not yet modern, clean, or simple found mechanisms of Orbyt's own beside the ones that the system already has: a state machine in shell that ends a daemon, although `procd` does so; an HTTP client written for `orbyt-sync`, although the image has `curl`; and a palette written twice, once for light and once for dark. The reader of a Pod's images was a program inside a program, and it missed the image of a container that begins with a block scalar.

## What Changes

- **Let `procd` end a daemon**: `orbyt_run` keeps the setup and the removal of a daemon's kernel state. A daemon that ignores its signal is killed by `procd`, and the service's stop removes what it leaves.
- **Download a release in the order it is trusted**: the signed manifest first, then the files that it lists, by `curl`. Nothing else in the package archive is unpacked, so there is nothing to refuse.
- **One color, one line**: the theme's tokens name the light and the dark shade together, by `light-dark()`.
- **The images of a Pod in a program of their own**: it follows block scalars and lists wherever they stand in a container.
- **One source for each fact**: the running system from `procd`'s `system board`, the slots' functions from one library, a package's files as they are in the repository.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release/device-sync`: the manifest is admitted before anything else is downloaded, and an archive's other files are left out instead of refused.
- `network/transparent-proxy`: a `sing-box` that hangs is stopped whole.

## Impact

- Firmware: `feed/utils/orbyt-run/`, `feed/utils/orbyt-sync/`, `feed/utils/orbyt-containers/`, `feed/utils/orbyt-daemons/`, `feed/utils/orbyt-ab/`, `feed/utils/orbyt-metrics/`, `feed/utils/orbyt-keyring/`, `feed/net/sing-box/`, `feed/net/einat/`, `feed/luci/luci-theme-corona/`, `feed/luci/luci-app-orbyt/`.
- Patches: `patches/openwrt/` loses its patch for `ucode-mod-uclient`, which nothing in the image uses any more; it stays in `docs/upstream/`.
- Documents: `docs/release-flow.md`, `docs/patches.md`, `docs/undefined-behavior.md`.
- Tests: `tests/release/device_sync/`, `tests/network/`, `tests/unit/`, `tests/orbyt_tests/`.
- CI: the change triggers `check.yml` and the full `build.yml` pipeline on both boards.
