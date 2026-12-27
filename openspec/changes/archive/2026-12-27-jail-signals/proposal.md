# Proposal

## Why

On 2026-12-24 an emulated R6S came back from a reboot without DHCP: for the 180 s the test waits, no LAN client got a lease (build 51619270320, the `containers` suite). ujail, which starts a jailed service, stops for good when a signal reaches it while it waits for its child, and procd takes the service for running. dnsmasq is the service that meets it: OpenWrt's init script, since the pins of that day, configures dnsmasq some seconds after boot and reloads it again as the interfaces come up. On a real router the moment is short, but it ends in a LAN without DHCP and DNS until someone restarts dnsmasq.

## What Changes

- **ujail reads on after a signal**: a procd patch (openwrt 0076), one line.
- **A program connects to ubus through a signal**: a ubus patch (openwrt 0084). Without it, a signal while ubusd's answer is awaited ends ujail and dnsmasq, and procd starts them again 5 s later.
- **Tests** that signal dnsmasq while it starts, and a jail while it waits for ubusd, on both boards.
- **A failed wait for the LAN clients** reports dnsmasq's log and processes too.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/base-system`: a service signalled while it starts serves.

## Impact

- `patches/openwrt/0076`, `0084`; `docs/patches.md`.
- `tests/firmware/test_base_system.py`, `tests/orbyt_tests/services/online.py`.
