# Proposal

## Why

On 2026-12-18 the maintainer asked for a subscription engine and a front end of Orbyt's own, with sing-box as the default backend, honk marked experimental, and a switch between the two that keeps their behavior the same: "我自己做订阅引擎和前端，后端默认singbox，honk标为实验。有一个切换按钮二选一。可行吗，二者在行为上保持一致。" On 2026-12-20 they started the work ("我们开singbox honk吧"), asked that each pull request of the round be merged once CI is green, and that the code end clean, modern and general, with no old debt left ("记得最后代码美观现代通用不留旧债务").

Today the proxy's configuration is honk's own: `honk/*.dae.enc` in the private repository, in dae's syntax, with honk fetching its subscriptions itself. Two backends that behave alike need one description of the proxy that neither owns, and an engine that turns it into each backend's configuration: then subscriptions, node selection and the rules are decided once, by Orbyt, and the backends only carry them out. This change is the first step: the model and the engine, rendering honk's configuration alone, with honk's behavior unchanged. sing-box, the switch and the front end follow in later changes.

## What Changes

- **A model of the proxy, in TOML.** `/etc/orbyt-proxy/*.toml`, merged in name order: general settings, subscriptions, own nodes, groups that select nodes by name, route rules, DNS, the API and geodata. It names nothing of a backend's, and refuses any key it does not know, so the firmware's own settings (the interfaces honk binds, its data directory, its DNS listener, the API's login mode) cannot be expressed.
- **The engine, `orbyt-proxy`**, a command in Rust in the workspace: it checks the model, fetches the subscriptions itself, direct, keeps each one's last good list of links, selects every group's nodes, and renders honk's configuration, which it writes only once honk's own check passes it. cron runs its update every hour; honk's init renders before every start and reload.
- **honk reads only what the engine renders.** honk's template configuration and the push path for `honk/*.dae.enc` go; the image ships a template model instead. honk no longer fetches subscriptions itself.
- **config-push pushes the model** (`proxy/*.toml.enc`) as the service `proxy`: validated by the engine and by honk's check of what it renders, written with every subscription fetched anew, honk's configuration rendered, honk restarted. The awk checks of honk's native API settings go: the model has no key for what they refused.
- `docs/ops.md`: the model's reference in place of honk's syntax notes; `docs/services.md`.

## Capabilities

### New Capabilities

- `network/proxy-engine`: the model, its subscriptions fetched direct and kept, node selection, nodes a backend cannot dial, and the backend's configuration rendered from the model.

### Modified Capabilities

- `network/transparent-proxy`: honk's configuration comes from the proxy's model (it replaces "Configuration management", whose LuCI save scenario goes: the model is pushed).
- `ops/config-push`: the proxy's model in place of honk's configuration, in the secrets, validation, the firmware's settings, the API's token mode, the upgrade and the push order.
- `storage/data-disk`: honk's data directory holds no subscriptions any more: the engine keeps them.

## Impact

- `crates/orbyt-proxy` (new), `crates/Cargo.toml` and `Cargo.lock` (serde, toml, regex, serde_json, rustls with ring), `crates/clippy.toml`.
- `feed/utils/orbyt-daemons` (the package `orbyt-proxy`, its template model, cron entry and keep.d), `feed/net/honk` (Makefile, init, uci-config; `files/config.dae` removed), `config/datapath.seed`.
- `scripts/config-init.sh`, `scripts/config-init.d/gitignore`, `scripts/config-push.sh`, `scripts/config-push.d/device.uc`.
- Tests: `tests/network/test_proxy_engine.py` (new), `tests/orbyt_tests/sandbox/subscriptions.py` (new) and the Releases stand-in serving subscriptions, `tests/orbyt_tests/services/datapath.py` and `config.py`, `tests/network/test_transparent_proxy.py`, `test_dns.py`, `tests/ops/test_config_push.py`, `tests/release/conftest.py`, `tests/verified-elsewhere.toml`.
- CI: the change touches code, so every push builds both boards in full; the network suite runs the new module, the ops suite the push's, and the PR drill compares an upgraded router with a fresh install, both on the model.
- The private repository moves from `honk/*.dae.enc` to `proxy/*.toml.enc`; its own pull request rewrites the rules as a model, and the maintainer enters the subscriptions, own nodes and API token anew. Nothing is released, so no router needs a migration. Until the front end lands and luci-app-honk goes, that page's editor shows the rendered file, and the reload a save there brings renders it anew from the model: the model is edited in the private repository.
