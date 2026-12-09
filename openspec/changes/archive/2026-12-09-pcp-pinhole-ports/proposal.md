# Proposal

## Why

On 2026-12-09 the maintainer asked for IPv4 and IPv6 to be checked for consistent, symmetric behaviour and permissions ("另外再检查一下ipv4和ipv6各行为以及权限的一致和对称性。仔细打磨。"), and chose every proposed change ("全部照建议改"). One was the image's:

- A LAN host may map no public port below 1024 over IPv4 (`96-orbyt-port-mapping`'s rules). Over IPv6 the same host asks by PCP for a pinhole, and miniupnpd 2.3.11 opens any port of its address: its permission rules are for IPv4 alone, and its PCP code checks no port, where its own IGD2 `AddPinhole` refuses one below 1024.

The others (IPv4-only DNS answers, IPv6 kept from leaving the internal zones for the WAN) went to the maintainer's private configuration: the image keeps a dual-stack LAN.

## What Changes

- **miniupnpd refuses a PCP pinhole to a port below 1024** (packages patch 0038, `PKG_RELEASE` 4), with `NOT_AUTHORIZED`, as `AddPinhole` does. Ports from 1024 up are opened as before.
- `docs/patches.md`: the patch's write-up; `docs/services.md`: an IPv6 port from 1024 up.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/port-mapping`: an IPv6 host opens a port of its own from 1024 up; a request for a port below 1024 is refused.

## Impact

- `patches/packages/0038-miniupnpd-no-PCP-pinhole-to-a-port-below-1024.patch`.
- Tests: `tests/network/test_port_mapping.py` (a host asks by PCP for port 80 of its IPv6 address and is refused), `mapping.PCP_NOT_AUTHORIZED`.
- A program that opened a low port of its host's IPv6 address by PCP gets `NOT_AUTHORIZED`; port mapping is off until the administrator turns it on.
