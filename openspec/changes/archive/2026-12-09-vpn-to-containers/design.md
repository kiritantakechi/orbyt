# Design

## Context

- 92-orbyt-services makes the `wg` and `tailscale` zones (input and forward REJECT) with forwardings to `lan` and `wan`, and `lan_podman`; podman's package makes the `podman` zone (input and forward REJECT, forwarding to `wan`, DNS allowed), in a uci-defaults script that may run after Orbyt's.
- 98-orbyt-vpn-dns is the pattern for a default that upgraded routers need too: its own marker, kept by keep.d, and a rule only for each zone that exists.
- Tailscale reaches a container's address through a subnet route for 10.0.10.0/24, which only the owner can advertise and the tailnet's administrator approve. The router as exit node does not: tailscaled takes the networks of the exit node's own interfaces out of the default routes it serves (`shrinkDefaultRoute`, a "guest wifi"), so a packet for 10.0.10.0/24 that comes by them is rejected by its filter.

## Goals / Non-Goals

**Goals:**
- A VPN's device reaches what a LAN host reaches behind the router: the LAN and the containers.
- One list of STUN and TURN ports, in qosify's rules and in the private configuration's honk rule.

**Non-Goals:**
- The router's own services from the VPNs (services/vpn: SMB, SSH, LuCI stay LAN-only).
- Containers opening connections to the LAN or the VPNs.
- Advertising 10.0.10.0/24 from the image: the login carries the owner's routes, and the tailnet's administrator approves them.
- Prioritising proxied voice: qosify sees a proxied flow's node and port, never its target's.

## Decisions

### D1. A forwarding from each VPN zone to podman, once

`99-orbyt-vpn-containers` sets `firewall.<zone>_podman` (src `<zone>`, dest `podman`) for `wg` and `tailscale`, each where its zone exists, and marks `/etc/orbyt-vpn-containers`. The destination zone may not exist yet on a first boot, as for 92's `lan_podman`: fw4 reads the forwardings when it loads, after every uci-defaults script has run.

Alternatives considered: adding them to 92 (only fresh configurations would get them); a forwarding into `lan` and `podman` both from one zone list (one more abstraction for two lines).

### D2. qosify's STUN/TURN ports are the configuration's

`udp:5349-5350 voice` joins 3478-3481 and 19302-19309. The private configuration's webrtc rule names the same three ranges.

## Risks / Trade-offs

- [A container service meant for the LAN alone] → it is now reached from the owner's VPN devices too; a container that must not be reached is kept out by a rule of the owner's.
