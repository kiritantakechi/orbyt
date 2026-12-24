# Tasks

## 1. The patch (design D1)

- [x] 1.1 openwrt patch 0076, with its write-up in `docs/patches.md`.

  Verify: `just patch`; procd compiles; ujail with the signal held to the moment, with and without the patch (the write-up's log).

## 2. The tests (design D2)

- [x] 2.1 dnsmasq signalled while it starts; dnsmasq's log and processes in the report of a failed wait for the LAN clients.

  Verify: `just check`; the `system` suite on both boards.

## 3. Verification

- [ ] 3.1 CI on the branch: every suite passes on both boards.
