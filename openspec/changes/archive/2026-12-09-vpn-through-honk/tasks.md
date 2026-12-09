# Tasks

## 1. honk (design D1, D2)

- [x] 1.1 `HONK_LAN` names wg0; the template's comment and the package's description name it; `PKG_RELEASE` up.

  Verify: shellcheck passes; the VPN test finds honk's `_l3` programs on wg0 and a WireGuard peer's proxied target seen from the proxy node, its direct target from the WAN address; the bind test counts wg0 on the LAN side.

- [x] 1.2 The firmware's settings bind the DNS listener as `tcp+udp://127.0.0.1:5353`.

  Verify: `honk-core check` takes the entry the init writes; the DNS test resolves an external name over TCP through dnsmasq, and honk's cache holds it; the listener test still finds only 127.0.0.1:5353.

## 2. Documents and tests

- [x] 2.1 `docs/services.md`: WireGuard's traffic goes through honk.
- [x] 2.2 The probe's `resolve` takes `--tcp`; the `wireguard` fixture routes the direct target through the tunnel too.

  Verify: `just check` and the unit tests pass; `openspec validate --all --strict` passes.
