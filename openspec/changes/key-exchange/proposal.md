# Proposal

## Why

The image carries two TLS libraries. OpenSSL 3.5 is there for wget (acme.sh), ttyd and the `openssl` command, and mbedTLS 3.6, OpenWrt's default, serves everything else that speaks TLS: uhttpd and uclient-fetch through ustream-ssl, apk, and curl, which dynamic DNS and acme.sh call. mbedTLS has no post-quantum key exchange, so LuCI over HTTPS, the release sync's downloads and the Cloudflare API calls are agreed with X25519 alone: traffic recorded today can be read once a quantum computer breaks it. OpenSSL 3.5 offers X25519MLKEM768, the hybrid of X25519 and ML-KEM-768, first, and current browsers, Cloudflare and OpenSSH 10 offer it too.

SSH is halfway there: dropbear offers sntrup761x25519-sha512, but not mlkem768x25519-sha256, which OpenSSH asks for first since 10.0 and which OpenWrt leaves off.

## What Changes

- uhttpd, uclient-fetch, apk and curl take OpenSSL: `libustream-openssl`, `apk-openssl` and libcurl's OpenSSL backend in place of their mbedTLS builds; mbedTLS leaves the image.
- ustream-ssl's OpenSSL backend behaves as its mbedTLS backend where uclient relies on it: it checks the server's name when the handshake ends within `ustream_ssl_init`, and ends the stream at an EOF without `close_notify` (openwrt patches 0062, 0063).
- dropbear gains `mlkem768x25519-sha256` beside `sntrup761x25519-sha512`.
- The tests offer or accept the post-quantum exchanges alone, so that a classical one cannot stand in.

## Capabilities

### New Capabilities

- `firmware/key-exchange`: one TLS library; the hybrid post-quantum key exchange over TLS, as server and as client, and over SSH.

### Modified Capabilities

None.

## Impact

- `config/system.seed`: the TLS packages and dropbear's option.
- `patches/openwrt/0062-…`, `0063-…`: two ustream-ssl patches; their write-ups in `docs/patches.md`.
- `tests/firmware/test_key_exchange.py`; `tests/orbyt_tests/device/router.py` (`is_reachable` offers one key exchange when asked); `tests/orbyt_tests/sandbox/group_echo.py`, a server that takes one group and names it, and `serve_https`'s `groups`; the build workflow's `system` suite runs the new module.
- `docs/services.md`: the key exchange.
- CI: a seed changes, so the pull request runs the full build; curl, apk and ustream-ssl are built anew, and their warnings meet the UB register.
