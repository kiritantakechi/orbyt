# Proposal

## Why

On 2026-12-25 a download of 1 MiB on an emulated R4S was counted for no one: 120 s after it, its device had 1 KB more, the control connection's (build 51687971048, the `honk-services` suite). nlbwmon reads the kernel's connection counters every 30 s with a dump that zeroes them, and the kernel zeroes a connection's counters before it knows that they fit in the message it fills. The counts of a connection at a message's end are lost. The run left no trace of the reading, but its failure is what such a loss looks like, and nothing else found explains it. On a router in use, whose table fills many messages, that is some connections' traffic in most readings.

## What Changes

- **The kernel zeroes only the counters it returns**: a kernel patch (openwrt 0082), the first beside BBRv3's. The rule that nothing else changes the kernel's source names it as the one exception.
- **A test** that counts hundreds of connections at once, on both boards.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/kernel`: the fix of conntrack's counts beside BBRv3 among the kernel's patches.
- `services/traffic-accounting`: every connection counted, however many there are.

## Impact

- `patches/openwrt/0082`; `docs/patches.md`, `docs/kernel.md`.
- `tests/firmware/test_kernel.py`, `tests/services/traffic_accounting/test_counts.py`, `tests/orbyt_tests/services/accounting.py`; netprobe's `flows` takes a source address and a size.
