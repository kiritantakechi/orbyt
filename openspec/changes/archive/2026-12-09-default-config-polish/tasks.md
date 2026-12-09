# Tasks

## 1. honk (design D1 to D3)

- [x] 1.1 `feed/net/honk/files/config.dae` becomes the one template: `bootstrap_resolver`, `dial_mode`, `check_interval`, the `dns` section with `alidns` direct, `dip(geoip: private) -> direct(must)`, an empty `node` section, the `proxy` group and the commented lines for nodes. config-init copies it; `scripts/config-init.d/honk/` goes. `PKG_RELEASE` up.

  Verify: `honk-core check`, built from the pinned release with the package's patches, takes the template in the entry the init writes, and the template with its commented lines in use, one node and one subscription.

- [x] 1.2 The init's lifeline rule names `dnsmasq` beside `udhcpc`, `odhcp6c` and `ntpd`.

  Verify: `honk-core check` takes the entry with the rule.

## 2. The image's defaults (design D4, D6)

- [x] 2.1 `97-orbyt-log-buffer`: `log_buffer_size` 1024 while unset.

  Verify: shellcheck passes; `docs/conventions.md` names it among the defaults for one option.

- [x] 2.2 `98-orbyt-vpn-dns` and `keep.d/orbyt-vpn-dns`: `Allow-DNS-wg` once, where the `wg` zone exists.

  Verify: shellcheck passes; `docs/conventions.md` names it among the batches.

## 3. The private repository's skeleton (design D5)

- [x] 3.1 `uci/system.uci.tmpl` sets the time zone, Asia/Taipei (`CST-8`); `network.uci.tmpl` shows a WireGuard peer, commented; `secrets.yaml` says what each field holds.

  Verify: the unit test of the skeleton's time zone passes; `just check` passes.

## 4. The tests and the documents

- [x] 4.1 The tests: dnsmasq among `LIFELINES`; the image test reads the template as honk does and runs the init's check on it; logd's buffer; a WireGuard peer resolves a LAN name at 10.0.80.1; the `system` service in config-push's repeated push, and the zone after an upgrade there and in the upgrade drill.

  Verify: `just check` passes, spec-coverage counting the two new scenarios covered; the unit tests pass.

- [x] 4.2 `docs/ops.md` (the template, dnsmasq's lifeline, `system.uci.tmpl`, the native API's zones, 10.0.0.1), `docs/services.md` (WireGuard's DNS, the snapshots' time), `docs/release-flow.md` (the sync's time), the datapath seed's comment.

  Verify: `just check` passes.
