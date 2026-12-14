# Tasks

## 1. The ubsan profile on ci (design D1)

- [x] 1.1 `config/profiles` and `config/ubsan.seed`: the ubsan profile on ci; the unit tests of the composition compare it with ci.

  Verify: `just unit-test`.

## 2. The weekly run (design D1, D2)

- [x] 2.1 `build.yml`: the schedule, the `profile` input, `env.ORBYT_PROFILE` in every step that names a profile, the host stage's `profile` output; the workflow's variables all named `ORBYT_` (a `PROFILE` reached OpenWrt's make and chose no device).
- [x] 2.2 The guards: no compiler cache saved, no cache pruned, no image audit, no signing; the concurrency group per profile.
- [x] 2.3 Tests in `tests/build/test_ci.py`; `docs/ci.md`, `docs/undefined-behavior.md`.

  Verify: `just check` (actionlint) and `tests/build/test_ci.py` pass.

- [x] 2.4 Packages patch 0047: db's own libtool passes every sanitizer option (the first dispatched run stopped at db); its write-up in `docs/patches.md`.
- [x] 2.5 Openwrt patch 0021 checks the libtools a package's configure made, after it, not every copy its source carries (the second run stopped at db's unused copies); its write-up.

  Verify: db built natively with UBSan in trap mode under LTO imports no runtime; the hook, run as `package.mk` runs it, passes db with 0047 and refuses it without; `just check` (the write-ups) passes.

## 3. Verification

- [ ] 3.1 A dispatched run with `profile: ubsan` on the branch: both boards build, every suite runs, nothing is saved, pruned, signed or published.

  Verify: the run's jobs and the repository's caches after it; its traps, if any, fixed or recorded in `docs/undefined-behavior.md`.
