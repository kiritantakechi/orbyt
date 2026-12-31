# Tasks

## 1. DERP packaging, Dual-Mode TLS, and least-privilege isolation (design D1, D2, D3)

- [x] 1.1 Add `patches/packages/0029-tailscale-package-derper.patch` building `Package/tailscale-derper` alongside `tailscaled`, renumber `patches/packages/0030..0037`, and update `docs/patches.md` and `docs/optimization.md`.
- [x] 1.2 Create `feed/net/orbyt-derper` with `/etc/config/derper`, `/etc/init.d/derper`, `/etc/capabilities/derper.json` (`CAP_NET_BIND_SERVICE` alone, `no_new_privs`), sysupgrade retention, Dual-Mode certificate preparation (`/usr/libexec/orbyt-derper-prepare`), and `acme.issue`/`acme.renew` reload triggers.
- [x] 1.3 Add `derper` direct lifeline bypasses in `feed/net/sing-box` and `feed/net/honk`, enable `tailscale-derper` and `orbyt-derper` in `config/services.seed` and `scripts/image-audit.sh`, and add default-disabled `scripts/config-init.d/uci/derper.uci.tmpl`.

  Verify: `just patch` applies the `packages` series cleanly, and `tests/unit/test_tailscale_relay.py` verifies Dual-Mode ACME/self-signed certificate staging, expiry rotation, and stable `<hostname>.derp.internal` fingerprinting.

## 2. Dynamic WAN firewall sets and port-collision validation (design D4)

- [x] 2.1 Install `@tailscale_relay_tcp` and `@tailscale_relay_udp` `fw4` `nftables` fragments and `/usr/libexec/orbyt-tailscale-firewall` atomic set reconciler, registering POSIX shell wrapper `/usr/share/orbyt-derper/firewall.include` as an `fw4_compatible` script include via `/etc/uci-defaults/84-orbyt-derper`.
- [x] 2.2 Implement shared port-collision validation and Tailscale JSON / Headscale YAML snippet generation in `/usr/share/ucode/tailscale/relay.uc`, checking router listeners, mutual STUN/Peer Relay UDP overlap, and `einat.config.ports`.

  Verify: `tests/unit/test_tailscale_relay.py` covers port-collision checks against router services and `einat`, snippet rendering across self-signed and ACME modes, and atomic `nftables` set updates.

## 3. Peer Relay and modular LuCI Tailscale management (design D5, D6)

- [x] 3.1 Add accessible `page.copy` and `page.snippets` primitives, styles, and Simplified Chinese translations to `feed/luci/luci-lib-page`.
- [x] 3.2 Refactor `feed/luci/luci-app-tailscale` into modular `node`, `derp`, and tabbed `settings` ucode/JS modules with complete Simplified Chinese translations, preserving Peer Relay across web logins and reconciling `@tailscale_relay_udp` across `login`, `logout`, `up`, `down`, and `set`.

  Verify: `just check` (including `eslint`, `ucode`, `forbidden-patterns`, and `test_web_pages.py` translation/token/ACL checks) passes with zero warnings.

## 4. System tests and documentation (design D1, D2, D3, D4, D5, D6)

- [x] 4.1 Cover all modified and added `services/vpn` scenarios across `tests/services/vpn/` and hermetic unit tests in `tests/unit/test_tailscale_relay.py`.
- [x] 4.2 Update `docs/services.md` and `docs/ops.md` for Peer Relay, native DERP Dual-Mode TLS, client verification, dynamic `fw4` sets, daemon capabilities, and `uci/derper.uci.tmpl`.

  Verify: `just check` and `just unit-test` pass locally, and the `services` system-test suite passes on emulated routers.

## 5. Verification

- [ ] 5.1 Pass CI on the pull request branch across `check` and every system-test suite on both boards, and record the passing workflow run number.

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
