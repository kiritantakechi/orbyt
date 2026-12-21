# Tasks

## 1. The engine (design D2, D4)

- [x] 1.1 `orbyt-proxy status`: the selected backend, the model's subscriptions as the cache holds them, its nodes, the nodes each backend leaves out, the API without its token, each backend's web UI path; a model that does not load said by its first error.
- [x] 1.2 The lock of `fetch`, `update` and `use` (`/var/lock/orbyt-proxy`), logged while it waits; `update --all`.

  Verify: `cargo test`, `cargo clippy --all-targets` and `cargo fmt --check` in `crates/`; `orbyt-proxy status` on the test model and orbyt-config's rules.

## 2. The page (design D1, D3, D5, D6)

- [x] 2.1 `feed/luci/luci-app-orbyt-proxy`: the menu entry Services → Proxy, the grant, the backend `luci.orbyt-proxy` with `status`, `start`, `stop`, `restart`, `enable`, `disable`, `update` and `use`, detached where they wait, refused while busy.
- [x] 2.2 The view: the state, the subscriptions, the recent messages, the operations, the switch's dialog, the start at boot; honk marked experimental from the backend's status; the web UI's link.
- [x] 2.3 The Simplified Chinese catalogue, from LuCI's scanner, each string several apps show translated as they do.

  Verify: `just check` (eslint, ucode, order).

## 3. luci-app-honk and its feed gone (design D1)

- [x] 3.1 `upstream.lock` without daeuniverse; `patches/daeuniverse` removed; the series in `tests/orbyt_tests/model/patches.py`; `config/datapath.seed` and `scripts/image-audit.sh` take luci-app-orbyt-proxy.
- [x] 3.2 honk's init and uci defaults name the proxy's page; `feed/net/honk` and `feed/utils/orbyt-daemons` move up a release.

  Verify: `just check`; the release tests, the weekly bump's reviewed source among them.

## 4. Tests (design D7)

- [x] 4.1 `LUCI_ORBYT_PROXY`; the app in `tests/firmware/test_web_pages.py`, names matched whole.
- [x] 4.2 The page's state, update, switch, service and refusals while busy in `tests/network/test_proxy_engine.py`; the proxy turned off on its page in `tests/network/test_transparent_proxy.py`; each backend's web UI path in the harness's `Backend`.

  Verify: `just check`, spec-coverage with `--change proxy-page` among it; `just unit-test`.

## 5. Documents

- [x] 5.1 `docs/conventions.md` (the proxy's app, its menu entry), `docs/services.md` (the page), `docs/ops.md` (the page beside the push), `docs/patches.md`, `docs/upstream-lock.md`, `docs/release-flow.md`, `README.md`.
- [x] 5.2 sing-box-backend archived, its run's row in `docs/ci.md`.

## 6. Verification

- [x] 6.1 CI on the branch: every suite passes on both boards, the `proxy` suite against sing-box among them, every page drawn in a browser, and the PR drill's upgraded router equals a fresh install.
- [x] 6.2 Run 50792415313 at 4563fd7 passed every job, the R4S's storage suite and both boards' upgrade suites on their second attempt.
