# Tasks

## 1. The patch (design D1)

- [x] 1.1 openwrt patch 0076, with its write-up in `docs/patches.md`.

  Verify: `just patch`; procd compiles; ujail with the signal held to the moment, with and without the patch (the write-up's log).

- [x] 1.2 openwrt patch 0084 (design D3), with its write-up in `docs/patches.md`.

  Verify: `just patch`; ubus compiles; a jail signalled while ubusd is stopped, with and without the patch (the write-up's log).

## 2. The tests (design D2, D3)

- [x] 2.1 dnsmasq signalled while it starts; dnsmasq's log and processes in the report of a failed wait for the LAN clients.

  Verify: `just check`; the `system` suite on both boards.

- [x] 2.2 A jail signalled while it waits for ubusd.

  Verify: `just check`; the `system` suite on both boards.

## 3. Verification

- [x] 3.1 CI on the branch: every suite passes on both boards.

  Seen: build 51738435461 on 64bf46a (2026-12-25), every suite and both drills, each job on its first attempt; and with tasks 1.2 and 2.2, which came after it, build 52013737766 on 9dd6f8b3 (2026-12-26), every suite and both drills, each job on its first attempt.
