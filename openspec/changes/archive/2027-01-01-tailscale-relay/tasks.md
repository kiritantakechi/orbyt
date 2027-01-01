# Tasks

## 1. DERP server (design D1, D2, D3)

- [x] 1.1 Package `derper` in `tailscale-derper` with `patches/packages/0029-tailscale-package-derper-in-tailscale-derper.patch`, and move the patches after it up by one.
- [x] 1.2 Add `feed/utils/orbyt-tailscale` with the configuration, the jailed service, `orbyt-derper-prepare` for the keys and certificates, and what an upgrade keeps.
- [x] 1.3 Send `derper` direct in `feed/net/sing-box` and `feed/net/honk`, list the packages in `config/services.seed` and `scripts/image-audit.sh`, and add `scripts/config-init.d/uci/derper.uci.tmpl`.

  Verify: `just patch` applies the series, and `tests/unit/tailscale/test_derper.py` covers the choice of certificate, its fingerprint and end, the node key, the command line, and every setting that is refused.

## 2. WAN ports (design D4, D5, D7)

- [x] 2.1 Attach `derper`'s ports to its instance in `procd` as firewall rules.
- [x] 2.2 Add `orbyt-peer-relay`, which asks `tailscaled` for Peer Relay's port and has it as its service's rule.
- [x] 2.3 Add `tailscale.ports`, which names the holder of a port, and refuse such ports for both relays.

  Verify: `tests/unit/tailscale/` runs the three against stand-ins for `tailscaled`'s local API, `procd`, and `/proc`.

## 3. Tailscale's page (design D6, D7, D8)

- [x] 3.1 Add `page.snippet` to `feed/luci/luci-lib-page`, and keep the latest notification in sight in `feed/luci/luci-theme-corona`.
- [x] 3.2 Reach `tailscaled` through the local API alone, and split `feed/luci/luci-app-tailscale` into the node, the relays, and the settings.
- [x] 3.3 Translate every string into Simplified Chinese.

  Verify: `just check` passes, `tests/unit/tailscale/test_backend.py` covers the backend's operations, and `tests/services/vpn/test_page.py` passes in a browser.

## 4. Tests and documentation (design D1, D2, D3, D4, D5, D6, D7, D8)

- [x] 4.1 Cover the scenarios of `services/vpn` in `tests/services/vpn/`, and `derper` among the lifelines in `tests/network/transparent_proxy/test_routing.py`.
- [x] 4.2 Describe both relays in `docs/services.md`, and the lifeline, the template, and what the push resets in `docs/ops.md`.

  Verify: `just check` and `just unit-test` pass.

## 5. Verification

- [x] 5.1 Pass CI on the pull request across `check` and every system-test suite on both boards, and record the workflow run (PR #97: `build` run `#53082186690`).

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
