# Tasks

## 1. The default (design D1, D5)

- [x] 1.1 `/etc/config/orbyt-proxy`, `/lib/functions/orbyt-proxy.sh`, `Backend::DEFAULT` in `crates/orbyt-proxy`, `scripts/config-push.d/device.uc`: sing-box.
- [x] 1.2 No experimental mark in `luci.orbyt-proxy`, the view and the catalogue; sing-box first where the backends are listed.
- [x] 1.3 The engine's missing model an error of `load`; honk's `config_file` option and the push's checks for a router without the engine gone.
- [x] 1.4 `feed/net/honk`, `feed/net/sing-box`, `feed/utils/orbyt-daemons` and `feed/utils/orbyt-containers` up a release.

  Verify: `cargo test`, `cargo clippy --all-targets` and `cargo fmt --check` in `crates/`; `just check`; `tests/unit/test_shared_facts.py`.

## 2. The firewall (design D2)

- [x] 2.1 `feed/net/sing-box/files/fw4-input.nft` accepts the LAN side's redirected TCP connections; its devices held to `ORBYT_PROXY_LAN`.

  Verify: on an emulated router with sing-box, a WireGuard peer and a container reach a proxied target through the node and a direct one from the WAN's address, and the router's SSH and LuCI stay refused to the peer; services/vpn and services/containers in CI.

## 3. Tests against either backend (design D3, D4)

- [x] 3.1 The harness's `Backend`: `lan_bridge`, `lan_tunnel`, `wan`, `table`; sing-box unless `ORBYT_PROXY_BACKEND` names another.
- [x] 3.2 The tests that named honk ask `BACKEND`: the tc hooks' order, containers, the VPNs, file sharing, the base system, the health check, the config push, the device sync, the release drill.
- [x] 3.3 The traffic accounting's test of a proxied download, one for each backend.
- [x] 3.4 `build.yml`: `proxy` and `proxy-services` against honk, the services' tests of the proxy among them, every other suite against sing-box; `tests/build/test_ci.py`.
- [x] 3.5 The health check's tests give each check 10 seconds in place of 3, with which einat's failed now and then while the WAN dialled again.

  Verify: `just check`, `just unit-test`, `tests/build/test_ci.py`; every suite in CI.

## 4. Documents

- [x] 4.1 `README.md`, `docs/ci.md`, `docs/ops.md`, `docs/services.md`, `docs/release-flow.md`, `config/datapath.seed`.

## 5. Verification

- [x] 5.1 CI on the branch: every suite passes on both boards, `proxy` and `proxy-services` against honk among them, and the PR drill's upgraded router equals a fresh install.
- [x] 5.2 The run recorded here, and the times of the new and changed suites in `docs/ci.md`.

  Seen: build 51155855526 on 84b3711 (2026-12-22), every suite and both drills on their first attempt.
