# Proposal

## Why

A check of every part of the repository with inputs at their limits found states that the code does not expect. A subscription's link could add settings to `honk`'s configuration. `ksmbd.adduser` could end an unrelated process. A power cut could leave the DERP server with an empty key, or a new data disk without some of its subvolumes. Some pages showed a state that needs attention as one that is well.

## What Changes

- **Links stay within their quotes**: `orbyt-proxy` encodes what a link asks for before it writes it into `honk`'s configuration, and omits a node whose server would end the quotes.
- **Interim HTTP responses**: a subscription's fetch skips `1xx` responses, which a content delivery network may send ahead of the list.
- **`ksmbd`'s lock**: `ksmbd.mountd` holds a lock on its PID file, and the tools ask the kernel who holds it. A PID that another process has got since is no longer taken for the server.
- **The DERP server's keys**: each is on the disk before it takes its name.
- **A data disk whose set-up was cut short**: taking it in creates the subvolumes it lacks. The empty slots of a card reader are no longer offered as disks.
- **Terminal**: a shell opened after another learns the size of the terminal drawn for it.
- **Pages**: an almost full data disk is shown with a warning, a Pod that is partly up can be stopped as well as started, a long list of omitted nodes is folded, and the save buttons keep the same distance from their card on every page.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/proxy-engine`: links that cannot add to a configuration, and interim responses.
- `services/file-sharing`: another process with the server's old PID.
- `services/vpn`: the DERP server's keys after a power cut.
- `services/web-terminal`: the size of a shell opened after another.
- `storage/data-disk`: an interrupted set-up, and card readers without a card.
- `firmware/web-pages`: states that call for attention.

## Impact

- Patches: `patches/packages/0019-ksmbd-tools-let-the-kernel-say-who-holds-the-lock.patch`; the series after it moves up by one, to `0020` through `0038`.
- Packages: `crates/orbyt-proxy/`, `feed/utils/orbyt-data/`, `feed/utils/orbyt-tailscale/`.
- Web interface: `feed/luci/luci-app-orbyt/`, `feed/luci/luci-app-orbyt-proxy/`, `feed/luci/luci-app-tailscale/`, `feed/luci/luci-lib-page/`.
- Documentation: `docs/patches.md`, `docs/services.md`.
- Tests: `tests/services/file_sharing/`, `tests/services/web_terminal/`, `tests/storage/data_disk/`, `tests/firmware/`, `tests/unit/`.
- CI: `check.yml` and the full `build.yml` on both boards, as for any change outside documentation and specs.
