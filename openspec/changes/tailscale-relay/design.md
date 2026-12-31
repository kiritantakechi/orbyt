# Design

## Context

See `proposal.md` for motivation and scope. OpenWrt's `net/tailscale` package compiles only `cmd/tailscaled` (with embedded `tailscale` CLI) from the `tailscale.com` Go module, omitting `cmd/derper`. Meanwhile, Tailscale 1.106.5 supports native high-throughput UDP Peer Relay (`--relay-server-port`, `--relay-server-static-endpoints`) via `tailscale set`, and supports self-hosted DERP relays pinned by raw SHA-256 certificate digest (`CertName: "sha256-raw:<hex>"`) in both Tailscale ACL `derpMap` JSON and Headscale `regions` YAML without requiring a public domain name or inbound port 80.

## Goals / Non-Goals

**Goals:**
- Ship both Tailscale UDP Peer Relay and native `derper` DERP/STUN relaying disabled by default, with zero open WAN ports until explicitly enabled.
- Reuse existing `/etc/ssl/acme/` exact or wildcard certificates automatically when present, and fall back seamlessly to a persisted ECDSA P-384 self-signed certificate whose `sha256-raw:` fingerprint survives WAN IP changes and firmware upgrades.
- Isolate `derper` as an unprivileged user holding `CAP_NET_BIND_SERVICE` alone, authenticating relay clients against local `tailscaled` by default, and bypassing the transparent proxy directly.
- Open and close WAN relay ports atomically via named `fw4` `nftables` sets without reloading `fw4`, rejecting collisions with router services and `einat`.
- Manage node, Peer Relay, and DERP settings from a unified **VPN → Tailscale** LuCI page with ready-to-copy Tailscale JSON and Headscale YAML snippets.

**Non-Goals:**
- Running `derper`'s built-in Let's Encrypt HTTP-01/TLS-ALPN-01 ACME client or opening TCP port `80` on WAN (`acme.sh` DNS-01 already manages public certificates on Orbyt).
- Meshing multiple DERP nodes (`--mesh-psk-file`) on a single home router.

## Decisions

### D1. Package `derper` alongside `tailscaled` and house Orbyt lifecycle in `orbyt-derper`

`patches/packages/0029-tailscale-package-derper.patch` (`Upstream-Status: Pending`, renumbering `0029..0036` to `0030..0037`) extends `net/tailscale/Makefile` to set `GO_PKG:=tailscale.com` and `GO_PKG_BUILD_PKG:=tailscale.com/cmd/tailscaled tailscale.com/cmd/derper`, defining binary package `Package/tailscale-derper` (`DEPENDS:=$(GO_ARCH_DEPENDS) +ca-bundle`, `PROVIDES:=derper`, `USERID:=derper:derper`) installing `/usr/sbin/derper`. Building both binaries from the single `tailscale` source package eliminates duplicate source downloads and keeps `derper`'s local-API client verifier lockstep with `tailscaled`.

All Orbyt-specific policy—`/etc/config/derper`, `/etc/init.d/derper`, `/etc/capabilities/derper.json`, Dual-Mode TLS preparation, `fw4` `nftables` set fragments, dynamic firewall reconciliation, sysupgrade retention, and shared ucode module `tailscale.relay`—lives cleanly in `feed/net/orbyt-derper` without `Inappropriate` patches on `openwrt/packages`.

### D2. Dual-Mode manual TLS certificates with stable self-signed fingerprints

`derper` always runs with `-certmode=manual -certdir=/var/run/derper/certs -http-port=-1`. Before `derper` starts or reloads, `/usr/libexec/orbyt-derper-prepare` resolves the effective TLS hostname (`derper.config.hostname` if set, otherwise `<system-hostname>.derp.internal`), stages matching `<keyname>.crt` and `<keyname>.key` into `/var/run/derper/certs/`, and atomically writes `/var/run/derper/state.json`:

1. **ACME mode:** inspects `/etc/ssl/acme/` for an unexpired certificate with a matching private key covering `<hostname>` either directly (`<hostname>.fullchain.crt`) or via a single-label `*.<parent>` wildcard SAN. `/etc/init.d/derper` subscribes via `procd_add_raw_trigger` to `acme.issue` and `acme.renew` so freshly issued or renewed certificates replace staged certs and reload `derper` automatically.
2. **Self-signed fallback:** when no matching ACME certificate is available, reuses or generates (when missing, mismatched, or expiring within 30 days) a 397-day ECDSA P-384 self-signed certificate persisted under `/etc/derper/selfsigned/` (preserved across A/B sysupgrades alongside `derper`'s node key).

Using lowercase-normalized `<system-hostname>.derp.internal` when `hostname` is blank ensures the self-signed certificate and its `CertName: "sha256-raw:<sha256>"` digest never change when PPPoE or DHCP rotates the router's WAN IP. Generated Tailscale and Headscale snippets combine that stable `CertName` and `HostName` with live WAN IPv4 (`network.interface.wan`) and global WAN IPv6 (`network.interface.wan6`) addresses when `hostname` is unconfigured—emitting `"none"` for an absent IP family on single-stack WANs so clients never fall back to `.derp.internal` DNS queries or Happy Eyeballs dial delays—and omit raw-IP fields when an explicit DNS hostname is configured.

### D3. Least-privilege `derper` execution, client verification, and proxy lifeline

`/etc/init.d/derper` runs `/usr/sbin/derper` inside `procd` `ujail` as unprivileged `derper:derper` with `no_new_privs=1` and `/etc/capabilities/derper.json` granting strictly `CAP_NET_BIND_SERVICE` across effective, permitted, bounding, and ambient sets (preserving `CAP_NET_BIND_SERVICE` across `ujail` `execve()` for low ports such as `443` while dropping all root and network-administration capabilities).

`derper.config.verify_clients` defaults to `1` (`-verify-clients=true`), querying local `tailscaled` over `/var/run/tailscale/tailscaled.sock` so unauthorized third parties cannot use the router as an open relay; disabling `verify_clients` surfaces an explicit warning in LuCI. Both `sing-box` (`LIFELINE_USERS` and `process_name` bypass in `feed/net/sing-box/files/firmware.uc`) and `honk` (`pname(tailscaled, derper, cloudflared) -> direct(must)` in `feed/net/honk/files/init`) route `derper` traffic direct as a built-in lifeline independent of proxy health.

### D4. Lock-free dynamic WAN firewall sets and port-collision validation

`orbyt-derper` installs two `fw4` fragments: `/usr/share/nftables.d/table-pre/20-tailscale-relay.nft` declaring `set tailscale_relay_tcp` and `set tailscale_relay_udp` (`type inet_service`), and `/usr/share/nftables.d/chain-pre/input_wan/20-tailscale-relay.nft` accepting `tcp dport @tailscale_relay_tcp` and `udp dport @tailscale_relay_udp` on WAN input.

`/usr/libexec/orbyt-tailscale-firewall` computes the exact active relay ports—DERP TCP `port` when `derper` is enabled, STUN UDP `stun_port` when both `derper` and `stun` are enabled, and Tailscale Peer Relay UDP `relay-server-port` when `tailscaled` is authenticated and not `Stopped`—and updates both sets in a single atomic `nft -f -` transaction (`flush set` followed by `add element`) whenever `table inet fw4` is loaded. It never calls `/etc/init.d/firewall`, avoiding `fw4` lock contention and ruleset rebuilds, while idempotent `/etc/uci-defaults/84-orbyt-derper` registers POSIX shell wrapper `/usr/share/orbyt-derper/firewall.include` (invoking `/usr/libexec/orbyt-tailscale-firewall`) as an `fw4_compatible='1'` script include so full `fw4` reloads repopulate both sets automatically across both fresh boots and A/B sysupgrades.

Shared ucode module `/usr/share/ucode/tailscale/relay.uc` (`tailscale.relay`) validates enabled DERP TCP, STUN UDP, and Peer Relay UDP ports against fixed router ports (`53`, `67`, `68`, `546`, `547`), live UCI listeners (`dropbear`, `uhttpd`, `ksmbd`, `network.wg0`, `tailscale.settings.port`), mutual STUN/Peer Relay UDP overlap, and `einat.config.ports` whenever full-cone NAT is enabled, while allowing DERP to be disabled cleanly even if an external port overlap arose later.

### D5. Peer Relay via `tailscale set` with login preservation

Tailscale Peer Relay (`--relay-server-port` and `--relay-server-static-endpoints`) is read via `tailscale get --json` and updated via `tailscale set`. Because Tailscale 1.106.5 freezes `tailscale up` flags and `tailscale up --reset` clears `RelayServerPort` and static endpoints, LuCI's detached `login` flow snapshots current Peer Relay settings beforehand, reapplies `tailscale set` immediately after `tailscale up` completes, and runs `/usr/libexec/orbyt-tailscale-firewall`. `logout`, `up`, `down`, and `set` likewise invoke `/usr/libexec/orbyt-tailscale-firewall` so `@tailscale_relay_udp` closes immediately when the node disconnects or logs out.

### D6. Modular `luci-app-tailscale` and accessible snippet primitives in `luci-lib-page`

`luci-lib-page` gains two theme-token-compliant, inline-style-free UI primitives:
- `page.copy(getText, label)`: copies dynamic text via `window.navigator.clipboard.writeText` with an offscreen `<textarea>` `execCommand('copy')` fallback for HTTP LAN sessions, restoring prior focus and announcing `_('Copied')` or `_('Copy failed')` via an `opacity`-styled `role="status"` sibling without disabling the button.
- `page.snippets(key, items)`: renders an accessible ARIA `tablist`/`tab`/`tabpanel` bar with roving `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation, `hidden="until-found"` `beforematch` tab sync, a trailing `page.copy` action, and persistent active-tab memory across `page.follow` polling redraws.

`luci-app-tailscale` splits cleanly into `ucode/tailscale/{node,derp}.uc` (behind thin RPCD entry point `luci.tailscale`, keeping ACLs strictly on `ubus` with zero `"uci"` grants) and `resources/tailscale/{node,derp,settings}.js` orchestrated by `view/tailscale/tailscale.js`. The DERP status card surfaces endpoint/STUN state, certificate mode and `CertName`, client-verification warnings, copyable `Tailscale (JSON)` and `Headscale (YAML)` snippets, and `derper` syslog output; the unified `Settings` card organizes controls into `Node & routes`, `Peer relay`, and `DERP server` tabs and remains usable for DERP configuration even when `tailscaled` is stopped.

## Risks / Trade-offs

- [Dynamic WAN IP changes with blank DERP hostname] → The self-signed certificate's `sha256-raw:` digest stays constant because its subject/SAN uses `<system-hostname>.derp.internal`, while administrators using raw WAN IPs rather than DDNS in their tailnet `derpMap` must update the `IPv4`/`IPv6` fields in their control plane when their ISP rotates the WAN IP (configuring DDNS + `derper.config.hostname` avoids manual IP updates).
- [Disabling `verify_clients` when `tailscaled` is unauthenticated] → Leaving `verify_clients` enabled requires local `tailscaled` to be logged into the tailnet; administrators running a standalone Headscale DERP relay without logging the router itself into that tailnet can disable `verify_clients` explicitly, with a prominent warning on both the DERP card and settings tab.
