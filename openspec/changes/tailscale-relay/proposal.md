# Proposal

## Why

Tailnet peers behind symmetric NATs, CGNATs, or UDP-filtering networks fall back to shared public DERP servers with higher latency and throughput caps whenever direct WireGuard hole-punching fails, even when the Orbyt router itself holds a public IPv4/IPv6 WAN endpoint or full-cone NAT. Hosting Tailscale's native UDP Peer Relay and a dedicated `derper` DERP/STUN relay directly on the router gives tailnet and Headscale peers low-latency, end-to-end encrypted relay paths without external VPS infrastructure, while preserving Orbyt's least-privilege daemon isolation, zero-touch Dual-Mode TLS, lock-free firewall updates, and unified LuCI management.

## What Changes

- **Package `tailscale-derper` and `orbyt-derper`**: build `derper` alongside `tailscaled` from OpenWrt's single `tailscale` source package (`Package/tailscale-derper`, unprivileged `derper:derper` account), paired with `orbyt-derper` for Dual-Mode certificate staging, least-privilege `ujail` sandboxing (`CAP_NET_BIND_SERVICE` alone, `no_new_privs`, `--verify-clients` enabled by default), and transparent-proxy lifeline bypass in `sing-box` and `honk`.
- **Dual-Mode manual TLS (`-certmode=manual`)**: automatically stage matching `/etc/ssl/acme/` exact or `*.<parent>` wildcard certificates and reload `derper` on `acme.issue` and `acme.renew`; otherwise generate and persist a 397-day ECDSA P-384 self-signed certificate (defaulting to `<system-hostname>.derp.internal` when no hostname is configured so `sha256-raw:` fingerprint pinning stays constant across dynamic WAN IP changes).
- **Tailscale UDP Peer Relay**: manage `--relay-server-port` and `--relay-server-static-endpoints` via `tailscale set`, preserve them across LuCI web logins (`tailscale up --reset` drops `RelayServerPort`), and display active peer-relay paths in LuCI's peer table.
- **Lock-free dynamic WAN firewall sets and port-collision checks**: declare `@tailscale_relay_tcp` and `@tailscale_relay_udp` in `table inet fw4` and reconcile active DERP TCP, STUN UDP, and Peer Relay UDP ports atomically via `/usr/libexec/orbyt-tailscale-firewall` without reloading `fw4`, validating configured ports against router listeners and `einat.config.ports`.
- **Modular LuCI Tailscale application and snippet primitives**: split `luci-app-tailscale` into modular node, DERP, and tabbed settings ucode/JS components, and extend `luci-lib-page` with accessible `page.copy` and `page.snippets` primitives rendering copyable Tailscale ACL `derpMap` JSON and Headscale `regions` YAML snippets populated with live WAN IPv4/IPv6 addresses and `CertName`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/vpn`: add Tailscale UDP Peer Relay, native DERP/STUN relay with Dual-Mode TLS and dynamic `fw4` WAN set reconciliation, `derper` least-privilege sandboxing, and LuCI controls with copyable Tailscale and Headscale relay snippets.

## Impact

- Patches: `patches/packages/0029-tailscale-package-derper.patch` (renumbering existing `patches/packages/0029..0036` to `0030..0037`).
- Firmware and packages: `feed/net/orbyt-derper/` (including `/etc/uci-defaults/84-orbyt-derper` and `/usr/share/orbyt-derper/firewall.include`), `feed/net/sing-box/` (`Makefile`, `files/firmware.uc`), `feed/net/honk/` (`Makefile`, `files/init`), `config/services.seed`, `scripts/image-audit.sh`, `scripts/config-init.d/uci/derper.uci.tmpl`.
- Web interface: `feed/luci/luci-lib-page/`, `feed/luci/luci-app-tailscale/`.
- Documentation: `docs/patches.md`, `docs/optimization.md`, `docs/services.md`, `docs/ops.md`.
- Tests: `tests/unit/test_tailscale_relay.py`, `tests/services/vpn/`, `tests/suites.toml`, `tests/firmware/test_web_pages.py`.
- CI: changes outside documentation and specs trigger both `check.yml` and the full `build.yml` pipeline across `r4s` and `r6s`.
