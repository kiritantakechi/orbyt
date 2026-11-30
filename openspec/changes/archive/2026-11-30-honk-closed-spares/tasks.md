# Tasks

## 1. The mechanism, pinned (design D2, D3)

- [x] 1.1 honk-core's tests of a ready entry whose peer wrote and closed, and of one whose peer wrote and waits, beside the pool's own.

  Verify: on the series without 008, the first fails (the check never sees the FIN behind the bytes) and the second passes.

  Seen 2026-11-29, on the VM (aarch64 Linux, the tree's host Rust, `--no-default-features --features native-api`), the series' seven patches and the two tests: `test_pool_ready_fin_behind_bytes_evicted` failed ("the probe never observed the peer FIN behind its bytes", a hundred checks over a second), and the pool's five other tests of ready entries passed, the greeting's among them.

- [x] 1.2 The sandbox's TCP server reports when it answered a connection (`answered`), with its unit test.

  Verify: netprobe's unit tests pass; the time lies between the test's times around its probe.

  Seen 2026-11-29: netprobe's 23 unit tests pass on the VM.

- [x] 1.3 The scenario's test in `tests/network/test_transparent_proxy.py`.

  Verify: on the stack's image, without 008, it fails with answers older than their connections by the pause between two of them.

  Seen 2026-11-29, on the emulated R4S with the image of e4930ea (the Mac's load mean 5.1, max 9.9): the test failed. The answers to the first two connections were made 0.27 s and 0.23 s after the test took its time, their own; the answers to the next four were 2.97 s, 2.98 s, 2.97 s and 2.97 s older than their connections, the pause of 3 s: each was made for the connection honk kept ready after the connection before.

## 2. The patch (design D1)

- [x] 2.1 `feed/net/honk/patches/008`: the pool's check polls for the peer's close.

  Verify: honk-core's pool tests pass with the series, both of 1.1 among them; the feed's patches equal the series' commits; rustfmt has nothing to change.

  Seen 2026-11-29, as 1.1's with 008: the 99 tests whose names hold `pool::tests` pass, the pool's own 37 among them. The feed's eight patches equal `git format-patch --zero-commit --no-signature -N` of the eight commits on honk 0.1.0-beta.6's archive (sha256 as the Makefile's). rustfmt 1.95 (edition 2024) changes nothing in the two Rust files. The patch also amends honk's outbound design in both languages, which said buffered target data never makes a ready entry stale.

- [x] 2.2 The write-up in `docs/patches.md`, its verification log completed with 3.1 and 3.2. (`docs/supply-chain/honk.md` says of the series only that it touches no dependency, which holds.)

## 3. Verification (design D4)

- [x] 3.1 The R4S image with 008: the test of 1.3 and the network suite on the emulator, the Mac's load gated and sampled.

  Verify: every test passes; the build's warnings of the register's kinds are unchanged.

  Seen 2026-11-29, on the emulated R4S with the image of this change's head (the Mac's load mean 4.9, max 16.2 over 145 samples): 243 passed and 2 skipped in 2:24:39, the test of 1.3 among the transparent-proxy module's 27. The run held the network and services suites, the upstream-bump drill and device sync, the data disk's module, the register's tests (the two skipped are its tests of a trap, which only a ubsan build makes) and netprobe's unit tests. The build reported 49 UB-indicative warnings, as the image of e4930ea did.

- [x] 3.2 The R6S image with 008: the transparent-proxy module and the register's tests on the emulator.

  Verify: every test passes.

  Seen 2026-11-30, on the emulated R6S with the image of this change's head, the whole suite (the Mac's load mean 6.1, max 15.9 over 281 samples): 715 passed and 3 skipped in 4:40:34, the transparent-proxy module and the register's tests among them. The three skipped are the two tests of a trap, which only a ubsan build makes, and the test of the release keys, which only the release build carries. The build reported 49 UB-indicative warnings, as the R4S's did. (A first run ended at a tenth of the suite when the VM was restarted, 2026-11-29 21:52; this is the run started after it.)

- [x] 3.3 `just check`.

  Seen 2026-11-30: it passes on this change's head (spec coverage: 437 covered, 38 elsewhere, none missing).

- [x] 3.4 CI's release verification: the run that verifies the release this change lands in builds and tests both boards with it (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change. Seen: the stack's run on main at 811edcf (build 46311665624, 2026-11-30) failed the R4S's `services` job alone, in dynamic DNS's test of a redial, of a cause in ddns-scripts (dynamic-dns-ifup); main's run at 38456a2 with that change (build 46363563789, check 46363563812, 2026-11-30) is the release verification: every job passed on both boards, the upgrade drill included (`docs/ci.md`).

## Workflow follow-up

- The change branches from upnp-pcp's head and is the sixth of the stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp, honk-closed-spares), by the maintainer's decision of 2026-11-29: its head is the stack's final head, it is archived last, and the stack's one run on main is its release verification too.
- Nothing is submitted to daeuniverse/honk without the maintainer's consent; the patch is `Upstream-Status: Pending`.
