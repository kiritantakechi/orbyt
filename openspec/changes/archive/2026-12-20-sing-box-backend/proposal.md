# Proposal

## Why

On 2026-12-18 the maintainer asked for sing-box as the proxy's default backend, honk marked experimental, and a switch between the two that keeps their behavior the same: "我自己做订阅引擎和前端，后端默认singbox，honk标为实验。有一个切换按钮二选一。可行吗，二者在行为上保持一致。" On 2026-12-20 they started the work ("我们开singbox honk吧"), asked that each pull request of the round be merged once CI is green, and that the code end clean, modern and general, with no old debt left ("记得最后代码美观现代通用不留旧债务").

proxy-engine gave the proxy one model and an engine that renders honk's configuration from it. This change is the second step: sing-box as a backend rendered from the same model, the switch between the two, and the tests the backends share run against each. honk stays the default until sing-box has run on the maintainer's router; the front end, with the switch as a button and honk marked experimental, follows in a later change.

## What Changes

- **sing-box, the firmware's own package** (`feed/net/sing-box`, 1.14.10): a TUN with `auto_route` and `auto_redirect` that takes the LAN side and the router's own traffic, pre-match so that a rule that sends a flow direct by its address, port, process or user keeps it in the kernel, the router's lifelines kept out by user or program, the DNS listener on 127.0.0.1:5353, fw4's rules for the TUN shipped by the firmware so that sing-box never reloads the firewall, and a wrapper that removes what sing-box set up in the kernel once it exits, however it exits. sing-box runs as its own user with the capabilities its datapath takes. It ships disabled.
- **The engine renders sing-box's configuration** (`orbyt-proxy --backend sing-box`): every node sing-box can dial as an outbound, the others left out and named; groups as `selector` and `urltest`; the rules with `bypass` where pre-match can decide; geodata as meta-rules-dat's rule-sets; typed DNS servers; sing-box's own API with its token.
- **Each backend's own API and web UI.** sing-box's API is its own (gRPC and gRPC-Web, since 1.14), with the model's token; its web UI is SagerNet's sing-box dashboard, built from source into the firmware (`feed/net/sing-box-dashboard`) and served as it is, never downloaded. A page under an allowed host, through a TLS proxy such as a tunnel's public hostname, may call either backend's API: honk gets the host's HTTPS origin as `allow_origins`, which it needs beside `allowed_hosts`, and sing-box as its only origins but the listener's.
- **pin-audit reads pins to a commit**, against the head of their default branch, a source that is a submodule of another against the commit that one names, and each package's pnpm against its own source's `packageManager`.
- **One backend at a time.** `/etc/config/orbyt-proxy` selects `honk` or `sing-box`; `orbyt-proxy use <backend>` switches, rendering for the new backend first. A backend not selected refuses to start. What depends on the proxy, orbyt-sync's wait, wg0's bypass mark, config-push's service `proxy`, the health check, asks `/lib/functions/orbyt-proxy.sh` instead of honk.
- **DNS addresses parsed by the model**, at load, so that a model that loads renders for both backends.
- **Tests run against each backend.** The tests of the transparent proxy, its DNS, its engine and its state on the data disk are written once and run against the backend the session names; a test of one backend's own datapath is marked for it. A `proxy` suite per board runs them against sing-box.
- Archived, as implemented and verified: proxy-engine (pull request 64) and internal-domain (pull request 54), with their runs' rows in `docs/ci.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/transparent-proxy`: the requirements the backends share worded for either; sing-box's TUN, its privileges, the firewall it leaves alone, its API and dashboard, its sockets and its crash; honk's native API from a page under an allowed host.
- `network/proxy-engine`: nodes the selected backend cannot dial; one backend at a time and the switch.
- `network/dns`: the proxy's DNS listener and resolution for either backend.
- `storage/data-disk`: the backend's state follows the data disk, sing-box's cache as honk's state.
- `ops/config-push`: validation with the selected backend's own check.
- `build/ci`: the proxy's tests once more against sing-box.
- `release/upstream-bump`: the weekly report of the other pins reads pins to a commit and pins that follow a submodule.

## Impact

- `feed/net/sing-box` and `feed/net/sing-box-dashboard` (new); `feed/net/honk` (init, healthcheck, `honk.sh`); `feed/utils/orbyt-daemons` (`/etc/config/orbyt-proxy`, `orbyt-proxy.sh`); `feed/utils/orbyt-sync`; `files/etc/uci-defaults/92-orbyt-services`; `config/datapath.seed` (sing-box and its kernel modules); `config/marks.tsv`; `scripts/config-push.d/device.uc`; `scripts/image-audit.sh`; `scripts/pin-audit.sh`.
- `crates/orbyt-proxy`: the backends, sing-box's renderer and its outbounds, URIs, DNS addresses, `use`.
- Tests: `tests/orbyt_tests/services/datapath.py` (the `Backend`s), `fixtures.py` and `model/markers.py` (`proxy_backend`), `model/privileges.py` (ambient capabilities); `tests/network/test_transparent_proxy.py`, `test_dns.py`, `test_proxy_engine.py`; the proxy's state in `tests/storage/test_data_disk.py`; `tests/build/test_ci.py`; `tests/release/test_upstream_bump.py`; the suites that name honk's constants.
- CI: a `proxy` suite per board, one job each; every push builds both boards in full.
- The image grows by sing-box (41 MB for x86-64 in the spike, built with the same tags; the boards' build tells their size), its dashboard (8 MB, 5.6 MB of it a colour emoji font) and the TUN, NFQUEUE and inet-diag modules. Nothing is released, so no router needs a migration; a router with honk running stays on honk.
