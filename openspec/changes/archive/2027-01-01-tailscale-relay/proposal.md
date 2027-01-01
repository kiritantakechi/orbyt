# Proposal

## Why

Tailnet peers behind symmetric NAT, carrier-grade NAT, or UDP-filtering networks fall back to Tailscale's shared DERP servers whenever hole punching fails, with their latency and throughput caps, even when the router itself has a public address. A tailnet run by Headscale has no relay of its own at all unless its administrator hosts one. The router can be that relay: `tailscaled` already contains a UDP Peer Relay, and `derper` is Tailscale's DERP and STUN server.

## What Changes

- **`tailscale-derper` and `orbyt-tailscale`**: `derper` is built with `tailscaled` from OpenWrt's `tailscale` source package. `orbyt-tailscale` holds the router's part in both relays: configuration, services, certificates, and WAN ports.
- **DERP and STUN server, disabled by default**: it runs as its own unprivileged user, admits only the peers of the router's node, and bypasses the transparent proxy. It serves an ACME certificate for its hostname when the router has one, and otherwise a self-signed one that never expires, which clients pin by its fingerprint.
- **Peer Relay, disabled by default**: its port and static endpoints are settings of the node, on the page and through `tailscale set` alike, and survive a login from the page.
- **WAN ports that follow the services**: `fw4` admits what `derper` serves and the port on which `tailscaled` relays, as rules that both services attach in `procd`. A port that something else holds is refused with the holder's name.
- **Tailscale's page**: the two relays side by side below the node, with the DERP map entry (Tailscale JSON, Headscale YAML) and the policy grant for Peer Relay to copy, and one form for all settings. Its backend talks to `tailscaled` through the local API alone. `luci-lib-page` gains the text to copy, and the theme keeps the answer to an operation in sight on a long page.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/vpn`: Peer Relay, the DERP server and its privileges, the relays' ports, and both on Tailscale's page; logins and settings from the page keep what they do not name.
- `network/transparent-proxy`: `derper` is one of the lifelines that go direct.

## Impact

- Patches: `patches/packages/0029-tailscale-package-derper-in-tailscale-derper.patch`; the series after it moves up by one, to `0030` through `0037`.
- Packages: `feed/utils/orbyt-tailscale/` is new; `feed/net/sing-box/` and `feed/net/honk/` send `derper` direct; `config/services.seed` and `scripts/image-audit.sh` list both packages.
- Web interface: `feed/luci/luci-app-tailscale/`, `feed/luci/luci-lib-page/`, `feed/luci/luci-theme-corona/`.
- Operator configuration: `scripts/config-init.d/uci/derper.uci.tmpl`.
- Documentation: `README.md`, `docs/services.md`, `docs/ops.md`, `docs/conventions.md`, `docs/patches.md`, `docs/optimization.md`.
- Tests: `tests/services/vpn/`, `tests/unit/tailscale/`, and in the harness a stand-in for the router's Tailscale, a STUN probe, and a browser for every suite.
- CI: `check.yml` and the full `build.yml` on both boards, as for any change outside documentation and specs.
