# Proposal

## Why

honk splits only the LAN side's traffic: the image binds it to br-lan, podman0 and tailscale0 and never to the WAN (honk-datapath D4, `wan_interface: ''`), so whatever the router sends itself goes direct, whatever the rules say. What the router needs through the proxy got there by a detour: the release sync runs its download in a container on podman's network only so that its traffic enters honk from the container bridge (r4s-release-pipeline D4), and waits for honk to hold that bridge before the container's first request (firmware-hygiene D3). On 2026-12-07 the maintainer asked for honk to proxy the router's own traffic, cleanly and thoroughly rather than by another detour, and for the logic and patches that exist only because it did not to go.

## What Changes

- **honk binds the WAN.** The firmware's settings give honk `wan_interface: auto`: the interface that carries the default route, pppoe-wan, and whichever device carries it after a redial. The router's own TCP and UDP out of the WAN are split by the same rules as the LAN's.
- **The router's lifelines stay direct.** Rules of the firmware's, ahead of the configuration's, send direct whatever it says: the DHCP clients and the time sync (the router online, and on time for TLS), the Tailscale daemon and the Cloudflare tunnel's connector (remote access that does not depend on the proxy, so that a broken proxy can be mended from afar), and the UDP ports of the router's WireGuard servers, read from the network configuration.
- **Three fixes in honk, as patches meant for upstream:**
  - On the WAN egress, a packet honk passes continues the tcx chain: qosify classifies the router's direct traffic and honk's own connections to its nodes whichever attached first, and qosify on clsact still runs (network/tc-hook-order).
  - honk leaves a WAN's `accept_ra` of 0 alone. The firmware turns the kernel's handling of router advertisements off for new devices (`net.ipv6.conf.default.accept_ra=0`): on OpenWrt odhcp6c alone configures the WAN's IPv6, and the kernel's own addresses and default route beside netifd's would be a second owner of it.
  - On a network change, honk's connection pool drops the connections dialed from an address the host no longer has: after a redial they send nothing, and a flow that took one, the router's or the LAN's, stalled until its timeout.
- **The release sync downloads on the router.** `orbyt-sync` runs its fetch itself, once honk holds the WAN; the container, its root on the data disk, the readiness file the fetch waited for and the package's dependency on podman go.
- **The health check covers the WAN**: honk's check also requires its programs on the interface of the default route.
- **What named the old path is renamed**: the containers' scenario of a service's container that ended now names the containers' own service, which also ends once its Pods run (the netavark patch stays for it).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/transparent-proxy`: honk binds the WAN interface beside the LAN side; the router's own traffic is split by rule; the router's lifelines go direct; honk leaves the WAN's IPv6 to odhcp6c; the router's traffic falls back to direct too when honk stops.
- `network/tc-hook-order`: honk's WAN programs beside qosify's after einat's, in either order; honk's passes on the WAN continue the chain.
- `release/device-sync`: the sync downloads with the router's own traffic, once honk holds the WAN.
- `services/containers`: the requirement on a container restarted after a service ended names the containers' own service.

## Impact

- `feed/net/honk`: three patches, the init's settings and rules, its reload on network changes, `honk.sh`, the health check, a sysctl file, `PKG_RELEASE` and the description.
- `feed/utils/orbyt-sync`: `orbyt-sync` and `fetch` without the container; no dependency on podman.
- `scripts/config-init.d/honk/config.dae`, `feed/net/honk/files/config.dae`: their comments.
- Tests: `tests/orbyt_tests/services/datapath.py`, `tests/network/test_transparent_proxy.py`, `tests/network/test_tc_hook_order.py`, `tests/release/test_device_sync.py`, `tests/services/test_containers.py`. `tests/network/test_nat.py` and `tests/network/test_qos.py` keep their exact check of the WAN's programs: honk stays off there.
- `docs/services.md`, `docs/release-flow.md`, `docs/patches.md`.
- On a router upgraded to an image with the change, honk, while enabled, takes the router's own traffic at its next start; the data disk's `repo/.root`, the container's old root, goes at the first sync.
