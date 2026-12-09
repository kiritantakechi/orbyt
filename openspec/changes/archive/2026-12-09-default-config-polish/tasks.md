# Tasks

## 1. honk (design D1 to D3)

- [x] 1.1 `feed/net/honk/files/config.dae` becomes the one template: `bootstrap_resolver`, `dial_mode`, `check_interval`, the `dns` section with `alidns` direct, `dip(geoip: private) -> direct(must)`, an empty `node` section, the `proxy` group and the commented lines for nodes. config-init copies it; `scripts/config-init.d/honk/` goes. `PKG_RELEASE` up.

  Verify: `honk-core check`, built from the pinned release with the package's patches, takes the template in the entry the init writes, and the template with its commented lines in use, one node and one subscription.

- [x] 1.2 The init's lifeline rule names `dnsmasq` beside `udhcpc`, `odhcp6c` and `ntpd`.

  Verify: `honk-core check` takes the entry with the rule.

- [x] 1.3 The template's `dial_mode` is `domain++`, the maintainer's choice, with a comment that says what it does.

  Verify: `honk-core check` takes the template, and the template with its commented lines in use.

## 2. The image's defaults (design D4, D6, D7)

- [x] 2.1 `97-orbyt-log-buffer`: `log_buffer_size` 1024 while unset.

  Verify: shellcheck passes; `docs/conventions.md` names it among the defaults for one option.

- [x] 2.2 `98-orbyt-vpn-dns` and `keep.d/orbyt-vpn-dns`: `Allow-DNS-wg` and `Allow-DNS-tailscale` once, each where its zone exists.

  Verify: shellcheck passes; `docs/conventions.md` names it among the batches; run twice with uci on a scratch configuration, it adds each rule once, and none for a zone that is missing.

- [x] 2.3 `89-orbyt-hostname` becomes `89-orbyt-name` and also sets the SMB server's description to Orbyt while it is ksmbd's.

  Verify: shellcheck passes; run with uci on a scratch configuration, it keeps an administrator's description and does nothing without ksmbd's configuration.

## 3. The private repository's skeleton (design D5, D8, D9)

- [x] 3.1 `uci/system.uci.tmpl` sets the time zone, Asia/Taipei (`CST-8`); `network.uci.tmpl` shows a WireGuard peer, commented; `secrets.yaml` says what each field holds.

  Verify: the unit test of the skeleton's time zone passes; `just check` passes.

- [x] 3.2 `uci/qosify.uci.tmpl` holds the upload rate, at qosify's own until the owner sets it; `uci/dropbear.uci.tmpl` turns SSH's password logins off.

  Verify: `just check` passes; config-init writes both into a scratch repository.

- [x] 3.3 procd's instance parameter `keep_descendants` (patch 0058, which adds procd's 106) and dropbear's init setting it (patch 0059), with their write-ups in `docs/patches.md`; the scenario "A push that restarts the SSH server" in ops/config-push and its test (design D10).

  Verify: the series applies; procd's `service/instance.c` compiles; config-push's suite pushes the skeleton in one push, and the new test passes on both boards.

## 4. The tests and the documents

- [x] 4.1 The tests: dnsmasq among `LIFELINES`; the image test reads the template as honk does and runs the init's check on it; logd's buffer; the SMB server's description; a WireGuard peer resolves a LAN name at 10.0.80.1, a tailnet device at 10.0.0.1; the `dropbear`, `qosify` and `system` services in config-push's repeated push, and the zone and SSH's password logins after an upgrade there and in the upgrade drill.

  Verify: `just check` passes, spec-coverage counting the three new scenarios covered; the unit tests pass.

- [x] 4.2 `docs/ops.md` (a new router's steps, the template, dnsmasq's lifeline, `system.uci.tmpl`, `qosify.uci.tmpl`, `dropbear.uci.tmpl`, the native API's zones, 10.0.0.1), `docs/services.md` (the VPNs' DNS, the snapshots' time), `docs/release-flow.md` (the sync's time), the datapath seed's comment.

  Verify: `just check` passes.
