# Tasks

## 1. honk (design D1 to D4, D6, D8)

- [x] 1.1 The init's settings give honk `wan_interface: auto`; its entry routes the lifelines direct ahead of the configuration: `pname(udhcpc, odhcp6c, ntpd)`, `pname(tailscaled, cloudflared)`, and UDP from each WireGuard interface's `listen_port`; a change of the network configuration reloads honk, and so does the config push's reload of the network.

  Verify: the entry the init writes under a stand-in uci holds the ports of two WireGuard interfaces, in order; `honk check` takes an entry with the rules (the pull request's image).

- [x] 1.2 Patch 009: on the WAN egress, honk's direct verdict and its guard for its own and classified packets return `TC_ACT_UNSPEC`; the routing tests and the datapath design follow.

  Verify: honk-ebpf's objects build with the patch; honk-core's tests compile against them.

- [x] 1.3 Patch 010: honk leaves a WAN's `accept_ra` of 0 alone; `/etc/sysctl.d/20-honk.conf` sets `net.ipv6.conf.default.accept_ra=0`.

  Verify: honk-core's sysctl tests pass, the new one among them.

- [x] 1.4 `honk.sh`: `honk_wan`, and `honk_holds <device> [lan|wan]`; the health check requires the WAN programs on the default route's interface when there is one. The package's description, title and `PKG_RELEASE`.

  Verify: `honk_wan` under a stand-in `ip` picks the lowest metric's device, and prints nothing without a default route.

- [x] 1.5 Patch 011: on a network change, honk's connection pool drops the connections whose local address the host no longer has; honk's outbound design follows.

  Verify: honk-core's pool tests pass, the two new ones among them; the redial test of network/transparent-proxy fetches a proxied target from the router right after the redial, with a pooled connection from the old address.

## 2. The release sync (design D5)

- [x] 2.1 `orbyt-sync` runs `fetch` on the router, after waiting up to 120 s for honk's WAN programs while honk is enabled, and says that it waits; the container, `repo/.root`, the readiness file and the dependency on podman go.

  Verify: shellcheck and the static tests pass; the pull request's run of release/device-sync.

## 3. The tests and the documents (design D7)

- [x] 3.1 `tests/orbyt_tests/services/datapath.py`: honk's WAN programs, the order on pppoe-wan, the waits for honk on the WAN, the lifelines; `vpn.py`: the router dials wg-peer. The tests of network/transparent-proxy, network/tc-hook-order, release/device-sync and services/containers.

  Verify: `just check` passes, spec-coverage counting every new scenario covered; the unit tests pass.

- [x] 3.2 `docs/ops.md` (what honk's rules route), `docs/services.md`, `docs/release-flow.md`, `docs/patches.md` (patches 009, 010 and 011; the podman and netavark patches' reasons without the sync's container); the configuration templates' comments.

  Verify: `just check` passes.

## 4. Verification

- [x] 4.1 The pull request's run: the image with the patched honk, and the system suites on both boards. Build run 47869671808 on fee1a87 passed every job at the first attempt (2026-12-07); run 47833075294 on 7f59a12 had failed only network, on three test assumptions and on what patch 011 fixes.
- [x] 4.2 At archive: the Purpose of network/transparent-proxy says honk binds the WAN too (archive does not rewrite a Purpose). Archived 2026-12-09, with the Purpose rewritten and the added requirements moved to where those they replace stood.
