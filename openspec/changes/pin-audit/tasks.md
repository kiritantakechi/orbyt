# Tasks

## 1. The audit (design D1)

- [x] 1.1 `scripts/pin-audit.sh` and `just pin-audit`.
- [x] 1.2 `tests/release/test_upstream_bump.py`: a pin behind upstream and a pin that follows honk's, against local stand-ins of GitHub's repositories.

  Verify: `just check` and `just unit-test` pass; `test_a_pin_behind_upstream_is_reported` and `test_a_pin_that_follows_honk_s_is_audited_against_it` pass; `just pin-audit` on main reads every pin (2026-12-13: all current).

## 2. The weekly bump (design D2)

- [x] 2.1 `--into <file>`; bump.yml's step "Audit the other pins": the run's summary, and the pull request's text when upstream moved.
- [x] 2.2 `docs/upstream-lock.md`, `docs/release-flow.md`, `docs/ci.md`: the other pins and the report.

  Verify: `test_the_report_goes_below_the_pull_request_s_text` passes, with upstream moved and without a bump.

## 3. Verification

- [ ] 3.1 CI on the branch: the check job, and every suite on both boards.
- [ ] 3.2 The next weekly bump's run summary and pull request carry the report.

  Verify: every job passes, the run recorded in `docs/ci.md`; the next weekly bump's run shows the report in its summary and its pull request.
