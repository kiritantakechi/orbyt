# Tasks

## 1. The patch (design D1)

- [x] 1.1 openwrt patch 0082, with its write-up in `docs/patches.md`; the audit of the kernel's patches lets it through.

  Verify: `just patch`; the kernel's file compiles; the counts a zeroing dump returns against those the table held, with and without the patch (the write-up's log).

## 2. The test (design D2)

- [x] 2.1 Hundreds of connections at once, counted whole; netprobe's `flows` with a source address and a size.

  Verify: `just check`; the `services` suite on both boards.

## 3. Verification

- [x] 3.1 CI on the branch: every suite passes on both boards.

  Seen: build 51738435461 on 64bf46a (2026-12-25), every suite and both drills, each job on its first attempt.
