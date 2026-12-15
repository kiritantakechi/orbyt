# Design

## Context

- 92-orbyt-services makes the `wg` and `tailscale` zones (input and forward REJECT) with forwardings from each to `lan` and `wan`, and `lan_tailscale` from the LAN; `wg` has none from the LAN. Neither zone masquerades, nor does `lan`.
- 98-orbyt-vpn-dns and 99-orbyt-vpn-containers are the pattern for a default that upgraded routers need too: its own marker, kept by keep.d, and a section only where its zone exists. general-tests D1 requires an upgraded router to end as a fresh install of the same release does, which such a batch keeps true across the change.
- A WireGuard peer reaches the LAN at its hosts' own addresses and routes the LAN through its tunnel (`AllowedIPs` holding 10.0.0.0/24, or everything); a tailnet device does through the router's subnet route, which it accepts. Replies to the LAN take the same way back.
- honk's first rule in the image's template, and in the maintainer's configuration, sends every private address direct: 10.0.80.0/24 and 100.64.0.0/10 included.

## Goals / Non-Goals

**Goals:**
- A LAN host opens connections to a WireGuard peer, as to a tailnet device, TCP and UDP alike.

**Non-Goals:**
- The router's own services from the VPNs (services/vpn: SMB, SSH and LuCI stay LAN-only).
- Forwarding between two WireGuard peers, or between the two VPNs.
- What a peer lets in: its own firewall's to decide.

## Decisions

### D1. A forwarding from the LAN to the wg zone, once

`99-orbyt-lan-wireguard` sets `firewall.lan_wg` (src `lan`, dest `wg`) where the `wg` zone exists, and marks `/etc/orbyt-lan-wireguard`, which keep.d carries. It runs after 92, which makes the zone on a fresh configuration.

Alternatives considered: adding it to 92 (only fresh configurations would get it, and an upgraded router would no longer equal a fresh install); masquerading the LAN into the tunnel, so that a peer need not route the LAN (a game's host would see the router's address for every LAN player, and the tailnet's way has no masquerade either).

### D2. The tailnet's way, checked

`lan_tailscale` stays as 92 makes it. The requirement names both VPNs, and a test for each makes a LAN host reach the device: a TCP connection and a UDP datagram, each answered.

## Risks / Trade-offs

- [Every LAN host reaches the WireGuard peers' open services, as it did the tailnet's] → a peer's own firewall decides what it lets in; an owner who wants the LAN kept from them removes `lan_wg`, and the marker keeps it from coming back.
