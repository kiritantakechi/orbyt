# Tasks

## 1. The image (design D1, D2)

- [x] 1.1 `config/system.seed`: `libustream-openssl`, `apk-openssl`, `LIBCURL_OPENSSL`, their mbedTLS builds deselected; `DROPBEAR_MLKEM768`.

  Verify: `just config r4s dev` keeps every seed line; `.config` has `# CONFIG_PACKAGE_libmbedtls is not set`.

## 2. Tests and documents (design D3)

- [x] 2.1 `tests/firmware/test_key_exchange.py`; `Router.reachable` with one key exchange; the `system` suite runs the module.
- [x] 2.2 `docs/services.md`: the key exchange.

  Verify: `just check` and `just unit-test` pass; the system suite passes in CI on both boards.

## 3. Verification

- [ ] 3.1 CI on the branch: every suite on both boards.

  Verify: every job passes, the UB register check among them; the run is recorded in `docs/ci.md`.
