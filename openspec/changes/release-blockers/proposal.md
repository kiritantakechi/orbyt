# Proposal

## Why

The review of `main` ahead of the first stable release confirmed three defects that would reach every router: `dnsmasq` can block forever and take LAN DNS and DHCP with it, two LuCI pages run markup that a LAN device or a container puts in its name, and the proxy backend does not start while the data disk is full or read-only.

## What Changes

- **Keep `dnsmasq` answering**: carry two `dnsmasq` patches in the openwrt series. The first makes the sockets to upstream DNS servers non-blocking and takes a pending ICMP error that a resend returns as the server's answer; the second keeps the list of spare address entries intact when netlink loses a message during an address listing.
- **Show foreign names as text in LuCI**: backport upstream's fixes for the processes page, the bandwidth monitor's host details, and the port mapping tables.
- **Start the proxy without a writable data disk**: choose the state directory by writing to the data disk instead of testing its permission bits, which always pass for root, and fall back to RAM when the write fails. A reload that changes the state directory restarts the backend.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/dns`: fallback to the WAN's resolvers also holds while network interfaces come up.
- `storage/data-disk`: the proxy keeps its state in RAM while the mounted data disk takes no writes.
- `firmware/web-pages`: LuCI pages show names chosen by LAN devices and containers as text.

## Impact

- Patches: `patches/openwrt/0066`, `patches/openwrt/0067`, `patches/luci/0004`, `patches/luci/0010`, `patches/luci/0013`, with later patches of both series renumbered; `docs/patches.md`, `docs/undefined-behavior.md`.
- Firmware: `feed/utils/orbyt-data/`, `feed/utils/orbyt-daemons/files/orbyt-proxy/`; `docs/services.md`.
- Tests: `tests/network/test_dns.py`, `tests/storage/data_disk/test_proxy.py`, `tests/firmware/test_web_pages.py`, `tests/orbyt_tests/device/storage.py`, `tests/unit/test_portmap.py`.
- CI: the change triggers `check.yml` and the full `build.yml` pipeline on both boards.
