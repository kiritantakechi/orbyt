# Design

## Context

- OpenWrt's default image takes `libustream-mbedtls` (`DEFAULT_PACKAGES`), `apk-mbedtls` (implied by `USE_APK`) and libcurl's mbedTLS backend (the default of its choice). Each has an OpenSSL build of the same version. Orbyt's image already holds `libopenssl` 3.5: acme-acmesh needs wget-ssl and openssl-util, ttyd links libwebsockets-full and OpenSSL.
- ustream-ssl's OpenSSL backend sets ciphers and TLS 1.2 as the floor, and no groups: OpenSSL's default list applies, which since 3.5 puts X25519MLKEM768 first, with X25519 as its fallback.
- OpenWrt builds OpenSSL without disabling ML-KEM. dropbear 2026.94 has `DROPBEAR_MLKEM768`, off by default, and `DROPBEAR_SNTRUP761`, on.
- The upgrade drill boots the latest release, whose clients have mbedTLS, and syncs from the Releases stand-in: the emulated internet's servers must keep taking a classical exchange.

## Goals / Non-Goals

**Goals:**
- Every TLS connection the router makes or takes with its own libraries is agreed with X25519MLKEM768 when the peer can.
- One TLS library in the image.

**Non-Goals:**
- Post-quantum signatures: certificates and host keys stay ECDSA and Ed25519; browsers and ACME authorities do not take ML-DSA yet.
- Programs with TLS of their own (tailscaled, cloudflared, honk): theirs stays as their upstreams build it.
- Refusing a classical exchange: a peer without ML-KEM still connects.

## Decisions

### D1. OpenSSL for ustream-ssl, apk and curl

`config/system.seed` selects `libustream-openssl`, `apk-openssl` and `LIBCURL_OPENSSL`, and deselects their mbedTLS builds. Nothing else in the image depends on mbedTLS, so `libmbedtls` leaves it (seen in `.config` after `just config r4s dev`). OpenSSL's defaults are kept: no group list, so a new OpenSSL's choice of groups comes with it, and a client that offers no ML-KEM still gets X25519.

### D2. ML-KEM for SSH

`CONFIG_DROPBEAR_MLKEM768=y`. dropbear then takes both hybrids; a client chooses by its own order, and OpenSSH 10 puts mlkem768x25519-sha256 first.

### D3. Tested alone

- The web server: a client on the runner offers X25519MLKEM768 alone (Python's `ssl`, its OpenSSL 3.5) and reads the group agreed.
- The router's clients: openssl's test server on the emulated internet, at the Releases stand-in's address on a port of its own, takes X25519MLKEM768 and no other group; uclient-fetch and curl on the router fetch its page, which names the groups agreed. The stand-ins themselves keep their defaults (Context).
- SSH: `Router.reachable` offers one key exchange alone, each of the two in turn.
- The packages: none named for mbedTLS, the three in their OpenSSL builds, and curl reports OpenSSL.

## Risks / Trade-offs

- [New warnings] curl, apk and ustream-ssl compile other sources with OpenSSL, which may meet the UB register. → The build's check names any; each is fixed or reviewed.
- [Larger handshakes] ML-KEM's key shares add about 1.2 KB to a ClientHello and 1.1 KB to the server's answer; a middlebox that drops a ClientHello past one segment breaks the connection. → OpenSSL sends an X25519 share beside it, and browsers have sent such hellos since 2024.
