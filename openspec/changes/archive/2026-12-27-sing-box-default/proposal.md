# Proposal

## Why

The maintainer asked on 2026-12-18 for sing-box as the proxy's default backend and honk beside it as an experiment. The backend, the switch and the proxy's page came in sing-box-backend and proxy-page, with honk still the default until sing-box had run on the maintainer's router. On 2026-12-21 they settled both open points: "可以，singbox和honk同等地位，只是默认是singbox。" (the default moves now, and the two backends have equal standing), and, for the whole project, "我们不是还没有发布吗，你随便破坏性更改都可以。" (nothing is released, so nothing needs a migration).

With honk as the default, only the proxy's own tests ran against sing-box. Running every service against it on an emulated router before the move found one fault of the firmware: a WireGuard peer's connection to a proxied target was refused, and so would a container's and a tailnet device's have been. This change repairs it and has CI cover it.

## What Changes

- **sing-box is the default backend**: what `/etc/config/orbyt-proxy` ships with, and what the init scripts, the engine and the push take where the configuration names none.
- **Equal standing**: honk is no longer marked experimental, on the page, in its backend or in the documents.
- **The firewall lets in what sing-box takes from every device of the LAN side.** sing-box's table redirects a proxied TCP connection to the router itself. fw4 accepts that from the `lan` zone and rejects it from `podman`, `wg` and `tailscale`, whose zones keep the router's services from their devices. The firmware's rule for sing-box accepts such redirected connections, and nothing else, from the devices the proxy binds.
- **CI runs every suite against sing-box, and the proxy's tests once more against honk**, among them now the order of the tc hooks and the services' tests of what they have to do with the proxy: containers, WireGuard, the tailnet, the shares' announcer, the traffic accounting. They fill two suites, `proxy` and `proxy-services`.
- **The traffic accounting's limit is honk's alone**: what sing-box takes passes the router's connection table and is counted for its device. The specification and `docs/services.md` say so for each backend, and a test holds each to it.
- **No code for what never was released**: the engine no longer treats a router without a model as a state of its own (the image ships one), honk's rendered configuration has a fixed place (`option config_file` goes), and the push no longer asks whether the router has the engine.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/proxy-engine`: sing-box unless changed; the page without an experimental mark, and the engine's messages apart from the backend's (first-release-baseline D8).
- `network/transparent-proxy`: the firmware's firewall rules let in what sing-box takes from the LAN side.
- `network/tc-hook-order`: the hooks with either backend.
- `services/containers`, `services/vpn`, `services/file-sharing`, `firmware/health-check`, `ops/config-push`, `release/device-sync`: worded for the proxy, whichever backend runs it.
- `services/traffic-accounting`: what each backend's proxied connections count for.
- `build/ci`: the proxy's tests once more against honk.

## Impact

- `feed/utils/orbyt-daemons` (`/etc/config/orbyt-proxy`, `/lib/functions/orbyt-proxy.sh`), `feed/net/sing-box` (`fw4-input.nft`), `feed/net/honk`, `feed/utils/orbyt-containers`: each moves up a release. `feed/luci/luci-app-orbyt-proxy` and its catalogue.
- `crates/orbyt-proxy`: the default, a missing model an error like another.
- `scripts/config-push.sh`, `scripts/config-push.d/device.uc`.
- `.github/workflows/build.yml`: each suite's backend, the suites `proxy` and `proxy-services`.
- Tests: `tests/orbyt_tests/services/datapath.py` (each backend's programs and table), the tests that named honk, `tests/unit/test_shared_facts.py`, `tests/build/test_ci.py`.
- Documents: `README.md`, `docs/ci.md`, `docs/ops.md`, `docs/services.md`, `docs/release-flow.md`.
- A router that runs a development build keeps the backend its `/etc/config/orbyt-proxy` names; it moves with `orbyt-proxy use sing-box`. Code changes, so CI runs the full build.
