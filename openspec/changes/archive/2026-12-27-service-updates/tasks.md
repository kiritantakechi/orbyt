# Tasks

## 1. The patches (design D1, D2)

- [x] 1.1 openwrt patches 0085 and 0086, with their write-ups in `docs/patches.md`.

  Verify: `just patch`; procd compiles; both faults with and without the patches (the write-ups' logs).

## 2. The tests (design D3)

- [x] 2.1 A service whose variable changes in its last character, and one started again after its crashes.

  Verify: `just check`; the `system` suite on both boards.

## 3. Verification

- [x] 3.1 CI on the branch: every suite passes on both boards.

  Seen: build 52013737766 on 9dd6f8b3 (2026-12-26), every suite and both drills, each job on its first attempt.
