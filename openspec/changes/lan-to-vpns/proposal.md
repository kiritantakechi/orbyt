# Proposal

## Why

The audit of 2026-12-09 (vpn-to-containers) kept one asymmetry between the two VPNs on purpose: the LAN forwards to the tailnet (`lan_tailscale`, since r4s-services), whose devices may be reached at their tailnet addresses, but not to the WireGuard peers, each "a remote device that only answers" (92-orbyt-services). A LAN host answered a peer's connection and could not open one of its own: a game hosted on a phone or a laptop away from home, over WireGuard, could not be joined from the LAN, where it could over the tailnet.

On 2026-12-15 the maintainer chose to open both alike: "我觉得都放开吧，比如游戏联机也方便。" (open them both; it makes playing games together easier too).

## What Changes

- **The LAN reaches the WireGuard peers.** `99-orbyt-lan-wireguard` adds the `lan_wg` forwarding, once, where the configuration has the `wg` zone, so upgraded routers get it too. Nothing is masqueraded: a peer sees the LAN host's own address.
- **The LAN reaching the tailnet's devices becomes a requirement** with a test: the forwarding was there, nothing checked it.
- **Unchanged**: the VPN zones still reach no service of the router but DNS (services/vpn), nothing goes from one WireGuard peer to another, and the containers still open nothing towards the LAN or the VPNs.
- `docs/services.md` (VPN), `docs/conventions.md` (the batches of defaults), 92's comment, and the skeleton's `network.uci.tmpl` comment on a peer's section.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/vpn`: the LAN reaches the devices of both VPNs (new requirement).

## Impact

- `files/etc/uci-defaults/99-orbyt-lan-wireguard`, `files/lib/upgrade/keep.d/orbyt-lan-wireguard`, the comment of `files/etc/uci-defaults/92-orbyt-services`, `scripts/config-init.d/uci/network.uci.tmpl` (a comment).
- Tests: `tests/services/test_vpn.py` (a LAN host reaches wg-peer and ts-peer, TCP and UDP).
- CI: a change to `files/` starts the full build on every push; the services suite runs the new tests on both boards.
- A router whose owner keeps the LAN from the WireGuard peers on purpose removes `lan_wg` in its configuration; the marker keeps it from coming back. The private repository's `uci/network.uci.tmpl` takes the same comment.
