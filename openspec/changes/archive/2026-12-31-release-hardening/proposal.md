# Proposal

## Why

A second review of `main` ahead of the first stable release found eight defects in how the router behaves when something else goes wrong or someone means harm: a command line that still runs markup in LuCI, proxy rules by domain that carry containers past the firewall, rejected DNS names that resolve anyway, rules that stop working while a list is missing, a router open to the WAN when its firewall fails to load, a full system disk that boots with factory settings and no password, a data disk whose short dropout loses SMB writes and stops the proxy, and a first push whose subscriptions wait an hour.

## What Changes

- **Close the processes page for good**: read a process's owner as one word and show it as text.
- **Keep private networks out of the proxy's rules**: both backends leave them to the kernel ahead of the model's rules, and `honk` leaves TCP connections to the router's own addresses to the kernel.
- **Answer rejected DNS names with an empty answer** under `sing-box`, as `honk` does, so `dnsmasq` does not ask the WAN's resolvers.
- **Keep a rule's own domains and addresses working** under `sing-box` while a list beside them is not fetched yet.
- **Close the router when the firewall's ruleset fails**: backport `firewall4`'s fallback, and count it as a failed health check.
- **Survive a full system disk**: withhold 4 MiB of the overlay, and keep a UCI file whole when its commit fails.
- **Follow a data disk that drops out for a moment**: restart `ksmbd` on every unmount, and have a starting proxy backend notice the disk's events.
- **Fetch subscriptions once the WAN comes up**, beside the hourly run.
- **Smaller repairs**: snapshot pruning touches the job's own snapshots alone, WebSocket nodes offer no ALPN, DNS through a node uses TCP under `sing-box`, the shipped model checks nodes every 3 minutes, `procd` no longer uses a freed service, and the NanoPi R6S recovery steps say how to make the USB loader.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/web-pages`: a process's owner, state, and sizes come from the system alone.
- `firmware/health-check`: the firewall's fallback fails the check.
- `firmware/rootfs`: a full writable layer keeps its settings.
- `network/wan`: a firewall without its ruleset opens nothing to the WAN.
- `network/dns`: a name the proxy rejects gets an empty answer.
- `network/transparent-proxy`: an unfetched list leaves the rest of its rule in force.
- `network/proxy-engine`: due subscriptions are fetched once the WAN comes up.
- `services/containers`, `services/vpn`: private addresses and the router stay with the firewall under every rule.
- `services/file-sharing`: shares follow a data disk that drops out for a moment.
- `storage/data-disk`: pruning keeps an administrator's own snapshots, and a starting proxy follows the disk.

## Impact

- Patches: `patches/openwrt/0042`, `0049`, `0059`, `0060`, `patches/luci/0004`, `0006`, `patches/packages/0018`, `feed/net/honk/patches/012`, with later patches of both series renumbered; `docs/patches.md`, `docs/undefined-behavior.md`.
- Firmware: `crates/orbyt-proxy/`, `feed/net/honk/`, `feed/net/sing-box/`, `feed/utils/orbyt-ab/`, `feed/utils/orbyt-data/`, `feed/utils/orbyt-daemons/`, `scripts/config-push.d/`; `docs/ab-layout.md`, `docs/install.md`, `docs/ops.md`, `docs/services.md`, `docs/supply-chain/rkbin.md`.
- Tests: `tests/firmware/`, `tests/network/`, `tests/services/`, `tests/storage/data_disk/`, `tests/orbyt_tests/`, `tests/unit/test_unfetched_rule_set.py`.
- CI: the change triggers `check.yml` and the full `build.yml` pipeline on both boards.
