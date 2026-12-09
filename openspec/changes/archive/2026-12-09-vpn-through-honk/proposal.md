# Proposal

## Why

On 2026-12-09 the maintainer had the router's DNS and WebRTC leaks checked, and asked why WireGuard does not go through honk. Its traffic goes direct by design (r4s-services D7, services/vpn "Relation to the transparent proxy"): WireGuard was the way home with the home line's address, Tailscale the way split by honk. The maintainer chose one proxy for the whole network: "把WireGuard加进honk，honk作为全网统一代理。" A WireGuard device used as a full tunnel reached proxied targets from the line's address, outside the rules every other device follows.

The same check found that honk's DNS listener, which dnsmasq asks, is UDP alone (`127.0.0.1:5353`). dnsmasq asks its server over TCP what a client asks it over TCP, and again over TCP for an answer too long for UDP; the listener refuses it, and dnsmasq moves on to the WAN's resolvers, in the clear and outside honk's rules. The maintainer asked for it to follow the standard ("这个按规范来"): DNS over UDP and TCP alike.

## What Changes

- **honk binds wg0** on the LAN side, beside br-lan, podman0 and tailscale0, as it appears: a WireGuard device's traffic is split by honk's rules like the LAN's and the tailnet's. WireGuard's own packets, from its listen port, stay a lifeline (honk-router-traffic D2). A peer's DNS to the router's tunnel address stays dnsmasq's, by the entry's first rule.
- **honk's DNS listener takes TCP too**: `tcp+udp://127.0.0.1:5353`, still on the loopback address alone.
- The documents, the template's comments and the package's description follow; `PKG_RELEASE` up.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/vpn`: traffic entering through WireGuard is split by honk, as the tailnet's is.
- `network/transparent-proxy`: honk binds wg0 when it exists.
- `network/dns`: dnsmasq reaches honk's listener over TCP as over UDP.

## Impact

- `feed/net/honk/files/honk.sh` (`HONK_LAN`), `feed/net/honk/files/init` (the listener), `feed/net/honk/files/config.dae` and `Makefile` (words), `docs/services.md`.
- Tests: `tests/services/test_vpn.py` and its `wireguard` fixture, `tests/network/test_transparent_proxy.py` (the LAN side), `tests/network/test_dns.py` and the probe's `resolve --tcp`.
- A router whose WireGuard peers relied on leaving from the line's address now leaves by the rules; `sip(10.0.80.0/24) -> direct` in its configuration brings that back.
