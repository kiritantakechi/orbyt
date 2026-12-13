# Tasks

## 1. Publishing (design D1, D2)

- [x] 1.1 `scripts/release-publish.sh` becomes `scripts/release-assemble.sh` without `--upload`; `just release-assemble`.
- [x] 1.2 New `scripts/release-publish.sh <release>`: the assets against `SHA256SUMS`, then the commit's and branch's checks and `gh release create`; `just release-publish`.
- [x] 1.3 build.yml's publish job: Assemble, `actions/attest` with `subject-checksums`, Publish; `id-token: write`, `attestations: write`.
- [x] 1.4 `tests/release/test_publishing.py`: assembling then publishing; one test per new scenario; the drill and the sync tests assemble with `release-assemble.sh`.
- [x] 1.5 `docs/release-flow.md`: the attestation step and verifying a release; `docs/ci.md`: the publish job.

  Verify: `just check` and `just unit-test` pass; the new scenarios' tests need no build and pass locally (`pytest release/test_publishing.py`, deselecting the build's).

## 2. Immutable releases (design D3)

- [x] 2.1 `scripts/github-audit.sh` reads the setting; `tests/unit/test_github_audit.py`.
- [x] 2.2 `docs/release-flow.md`: setting immutability up.
- [ ] 2.3 Release immutability enabled on the repository.

  Verify: `just github-audit` with the maintainer's token reports it.

## 3. Verification

- [ ] 3.1 CI on the branch: the check job, and every suite on both boards.
- [ ] 3.2 The first release published after the merge carries attestations.

  Verify: every job passes, the run recorded in `docs/ci.md`; `gh attestation verify` accepts the first release's assets.
