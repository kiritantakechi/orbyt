# Tasks

## 1. The image (design D1, D2)

- [x] 1.1 `config/system.seed`: `libustream-openssl`, `apk-openssl`, `LIBCURL_OPENSSL`, their mbedTLS builds deselected; `DROPBEAR_MLKEM768`.

  Verify: `just config r4s dev` keeps every seed line; `.config` has `# CONFIG_PACKAGE_libmbedtls is not set`.

## 2. Tests and documents (design D3)

- [x] 2.1 `tests/firmware/test_key_exchange.py`; `Router.is_reachable` with one key exchange; `orbyt_tests.sandbox.group_echo` and `serve_https`'s `groups`; the `system` suite runs the module.
- [x] 2.2 `docs/services.md`: the key exchange.

  Verify: `just check` and `just unit-test` pass; the system suite passes in CI on both boards.

## 3. ustream-ssl's OpenSSL backend (design D4)

- [x] 3.1 openwrt patch 0062: the server's name checked while no peer name is set.
- [x] 3.2 openwrt patch 0063: an EOF without `close_notify` ends the stream.
- [x] 3.3 `docs/patches.md`: both write-ups.

  Verify: both apply with `-F0` to ustream-ssl 99f1c0d; uclient-fetch built with them at OpenWrt's pins fetches from a server that answers before it reads and closes without `close_notify`, and still fails a cut body and a wrong name; the system and release suites pass in CI on both boards.

## 4. Verification

- [ ] 4.1 CI on the branch: every suite on both boards.

  Verify: every job passes, the UB register check among them; the run is recorded in `docs/ci.md`.
