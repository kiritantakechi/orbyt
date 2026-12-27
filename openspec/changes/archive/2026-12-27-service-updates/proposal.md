# Proposal

## Why

procd runs a service with the configuration its init script gave it, unless the change is at the end of a value: the comparison that decides on a restart leaves the last 4 bytes out. A service that ends too often it gives up, and one that is then started again it gives up at the next crash. Both leave a service that looks configured or started, and is not. They were found on 2026-12-26 in the search for a LAN without DHCP after a reboot (build 51951802235).

## What Changes

- **A change at the end of a value restarts the service**: a procd patch (openwrt 0085).
- **A start or a restart counts its crashes from nothing**: a procd patch (openwrt 0086).
- **A test for each**, on both boards.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/base-system`: a service runs as it was last configured.

## Impact

- `patches/openwrt/0085`, `0086`; `docs/patches.md`.
- `tests/firmware/test_base_system.py`, `tests/orbyt_tests/device/procd.py`.
