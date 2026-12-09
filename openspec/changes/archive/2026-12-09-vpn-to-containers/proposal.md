# Proposal

## Why

On 2026-12-09, after WireGuard joined honk (vpn-through-honk), the maintainer asked where else one way into the router is treated unlike its peers ("还有哪里没有统一一致的，像WireGuard这次一样"), and chose to make every one found consistent ("都改吧，尽量统一一致"). Two were the image's:

- The LAN reaches the containers at their addresses on podman's network; the VPNs' devices reach every host of the LAN, but no container: the `wg` and `tailscale` zones forward to `lan` and `wan` alone (92-orbyt-services), and only the LAN forwards to `podman`. default-config-polish had left this to the owner; the maintainer wants it as for the LAN.
- qosify's voice rules (50-orbyt.conf) and the webrtc rule of the maintainer's honk configuration name STUN and TURN by two different lists of ports: qosify 3478-3481 and 19302-19309, honk 3478, 3479, 5349, 5350 and 19302-19309. Teams uses 3478-3481, TURN over DTLS 5350.

## What Changes

- **The VPNs reach the containers.** `99-orbyt-vpn-containers` adds `wg_podman` and `tailscale_podman` forwardings, once, for each of the two zones the configuration has, so upgraded routers get them too. Nothing goes back: containers still open nothing towards the LAN or the VPNs.
- **qosify's voice tin takes UDP 5349-5350 too**, so that its STUN/TURN ports are the configuration's (3478-3481, 5349-5350, 19302-19309), which the private configuration's webrtc rule now names alike.
- `docs/services.md` (the containers' zone, the VPN section, Tailscale's routes with 10.0.10.0/24, a WireGuard peer's `AllowedIPs`), `docs/conventions.md`, 92's comment.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/containers`: containers are reached from the LAN and from both VPNs, and reach none of them.

## Impact

- `files/etc/uci-defaults/99-orbyt-vpn-containers`, `files/lib/upgrade/keep.d/orbyt-vpn-containers`, `files/etc/qosify/50-orbyt.conf`, the comment of `92-orbyt-services`.
- Tests: `tests/services/test_containers.py` (a WireGuard peer and a tailnet device fetch the app's page), the `wireguard` fixture routes the app's address.
- A router whose owner kept its VPNs from the containers on purpose removes the two forwardings in its configuration; the marker keeps them from coming back.
