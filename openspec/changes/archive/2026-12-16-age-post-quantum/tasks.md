# Tasks

## 1. The key (design D1, D2)

- [x] 1.1 `scripts/config-init.sh`: `age-keygen -pq`, the key file in sops's order, the first post-quantum recipient, the note for a key file without one.
- [x] 1.2 `tests/ops/test_config_push.py`: a test for each scenario, the first in each of the key file's places.
- [x] 1.3 `docs/ops.md`: the key's places, a post-quantum key by name, the key a file of several gives; the move to one; the examples under `~/Projects`; `docs/release-flow.md` likewise.

  Verify: `just check` passes; the three tests pass on the workstation without a build (`pytest ops/test_config_push.py -k post_quantum`).

## 2. Verification

- [x] 2.1 CI on the branch: the check job, and every suite on both boards.

  Verify: every job passes, the run recorded in `docs/ci.md`.
