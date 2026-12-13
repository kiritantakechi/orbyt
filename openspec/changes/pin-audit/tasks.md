# Tasks

## 1. The audit (design D1, D2)

- [x] 1.1 `scripts/pin-audit.sh` and `just pin-audit`.
- [x] 1.2 bump.yml's step "Audit the other pins": the run's summary, and the pull request's text when upstream moved.
- [x] 1.3 `tests/release/test_upstream_bump.py`: one test per scenario, against local stand-ins of GitHub's repositories.

  Verify: `just check` and `just unit-test` pass; `just pin-audit` on main reads every pin (2026-12-13: all current).

## 2. Documents

- [x] 2.1 `docs/upstream-lock.md`: the other pins and the report.

## 3. CI

- [ ] 3.1 The next weekly bump's run summary and pull request carry the report.
