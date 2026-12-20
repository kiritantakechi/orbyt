# Proposal

## Why

On 2026-12-18 the maintainer asked for an engine and a front end of Orbyt's own for the proxy, sing-box the default backend and honk marked experimental, with a button that switches between the two: "我自己做订阅引擎和前端，后端默认singbox，honk标为实验。有一个切换按钮二选一。" On 2026-12-20 they started the work under the defaults they were told and left as they were: the front end a LuCI app of its own, luci-app-honk gone once it is in, honk's own web UI kept. They asked that the code end clean, modern and general, with no old debt left ("记得最后代码美观现代通用不留旧债务").

proxy-engine gave the proxy one model and an engine; sing-box-backend a second backend rendered from it and `orbyt-proxy use` to switch. The proxy still has no page of its own: LuCI shows daeuniverse's luci-app-honk, which edits honk's configuration that the engine now renders, and knows nothing of sing-box, the model, its subscriptions or the switch. This change is the third step: the proxy's own page, whichever backend runs it, in place of honk's.

## What Changes

- **The proxy's page** (`feed/luci/luci-app-orbyt-proxy`, Services → Proxy): the proxy's state, the selected backend with honk marked experimental, the model's subscriptions with their nodes and their last fetch, the nodes the backend leaves out, a link to the backend's own web UI and the proxy's last log lines; a start, a stop and a restart, an update of every subscription now, and the switch to the other backend, which asks first and names the nodes that backend leaves out; the start at boot. The model stays the configuration push's: the page changes nothing of it.
- **`orbyt-proxy status`**: what the page shows of the model, as JSON, nothing secret in it: no subscription's address, share link, node's address or token.
- **One run of the engine at a time.** `fetch`, `update` and `use` take a lock and wait for the run before; the page refuses what would run beside one, saying so. `update --all` fetches every subscription, due or not.
- **luci-app-honk and daeuniverse's feed go**: the feed brought luci-app-honk and its library alone (honk is a package of Orbyt's own feed), and its four patches with it. honk's own web UI, doona, stays, linked from the page as sing-box's dashboard is.
- Archived, as implemented and verified: sing-box-backend, with its run's row in `docs/ci.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/proxy-engine`: the proxy's page; one run of the engine at a time.
- `network/transparent-proxy`: the proxy turned off on its own page.
- `firmware/web-pages`: the proxy's app beside the apps of each software and Orbyt's own tools.
- `build/upstream-pinning`: three upstream repositories, three series of patches.
- `release/publishing`: the notes list the three repositories.
- `release/upstream-bump`: a source marked reviewed without daeuniverse's feed as its example.

## Impact

- `feed/luci/luci-app-orbyt-proxy` (new): menu, grant, the rpcd backend `luci.orbyt-proxy`, the view, the catalogue.
- `crates/orbyt-proxy`: `status`, the lock, `update --all`, each backend's web UI path.
- `upstream.lock`, `patches/daeuniverse` (removed), `tests/orbyt_tests/model/patches.py`, `config/datapath.seed`, `scripts/image-audit.sh`; honk's init and uci defaults name the page; `feed/net/honk` and `feed/utils/orbyt-daemons` move up a release.
- Tests: `tests/orbyt_tests/device/pages.py`, `tests/firmware/test_web_pages.py` (the app, whole names), `tests/network/test_proxy_engine.py` and `test_transparent_proxy.py` (the page's operations), `tests/release/test_upstream_bump.py` (a reviewed source of its own).
- Documents: `docs/conventions.md`, `docs/services.md`, `docs/ops.md`, `docs/patches.md`, `docs/upstream-lock.md`, `docs/release-flow.md`, `README.md`.
- The image loses luci-app-honk and luci-lib-daeuniverse and gains luci-app-orbyt-proxy with its Simplified Chinese catalogue. Nothing is released, so no router needs a migration.
