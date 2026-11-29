# Tasks

## 1. The mechanism, pinned (design D2, D3)

- [ ] 1.1 honk-core's tests of a ready entry whose peer wrote and closed, and of one whose peer wrote and waits, beside the pool's own.

  Verify: on the series without 008, the first fails (the check never sees the FIN behind the bytes) and the second passes.

- [ ] 1.2 The sandbox's TCP server reports when it answered a connection (`answered`), with its unit test.

  Verify: netprobe's unit tests pass; the time lies between the test's times around its probe.

- [ ] 1.3 The scenario's test in `tests/network/test_transparent_proxy.py`.

  Verify: on the stack's image, without 008, it fails with answers older than their connections by the pause between two of them.

## 2. The patch (design D1)

- [ ] 2.1 `feed/net/honk/patches/008`: the pool's check polls for the peer's close.

  Verify: honk-core's pool tests pass with the series, both of 1.1 among them; the feed's patches equal the series' commits; rustfmt has nothing to change.

- [ ] 2.2 The write-up in `docs/patches.md`; `docs/supply-chain/honk.md` where it describes the series.

## 3. Verification (design D4)

- [ ] 3.1 The R4S image with 008: the test of 1.3 and the network suite on the emulator, the Mac's load gated and sampled.

  Verify: every test passes; the build's warnings of the register's kinds are unchanged.

- [ ] 3.2 The R6S image with 008: the transparent-proxy module and the register's tests on the emulator.

  Verify: every test passes.

- [ ] 3.3 `just check`.

- [ ] 3.4 CI's release verification: the run that verifies the release this change lands in builds and tests both boards with it (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change.

## Workflow follow-up

- The change branches from the stack's final head (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) and is not one of the stack: it lands with the stack's release verification or after it, as the maintainer decides.
- Nothing is submitted to daeuniverse/honk without the maintainer's consent; the patch is `Upstream-Status: Pending`.
