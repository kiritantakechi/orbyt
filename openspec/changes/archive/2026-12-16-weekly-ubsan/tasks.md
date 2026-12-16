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

- [x] 2.6 Openwrt patch 0067: ucode writes an empty vector without handing `fwrite()` a null pointer (the first run's system suite trapped in `ucode -c` of every precompiled LuCI template); its write-up. The probe's tests name it by the file it ran, since the kernel keeps fifteen characters of a process's name.

  Verify: ucode built natively by GCC 15 with UBSan fails on the image's templates without 0067 and passes with it, writing the same bytes; `just unit-test` (the kernel's report as it is) and `just check` pass.
- [x] 2.7 A trap names its function (design D3): the ubsan seed keeps the symbol tables (strip `--strip-debug`, kernel modules stripped as in ci); `model/elf.function`, `device/ubsan.Functions` and the trap's place; the probe's tests expect `main`; `docs/undefined-behavior.md` and its Runs table.

  Verify: `just unit-test` (ELF files made in the tests; traps named through a stand-in); the next dispatched run names the probe's `main` and zsh's trap.
- [x] 2.8 A ubsan run's drill check named `upgrade-drill of the ubsan build` (design D2): a dispatched run's checks land on the pull request's head; `docs/ci.md`.

  Verify: `tests/build/test_ci.py` (the name reads the profile as `env` does) and `tests/release/test_upstream_bump.py` pass; actionlint in `just check`.
- [x] 2.9 Openwrt patch 0071: ncurses reads the numbers of an entry in the extended number format without shifting a byte into an `int`'s sign bit (the second run named zsh's trap at a web terminal's login: `convert_32bits` in libncursesw, reading xterm-256color); its write-up. The ubsan seed keeps symbol tables with `strip --strip-debug` in place of `CONFIG_NO_STRIP`, which left kernel modules their debugging information.

  Verify: ncurses built natively by GCC 15 with UBSan traps on xterm-256color without 0071 and reads it as an uninstrumented build does with it; `just check` (the write-up) passes.

- [x] 2.10 Checks ask for no module (design D4): honk's `honk_holds` and einat's check ask sysfs for the device before bpftool or ip ask the kernel, which would run its module loader for a device that is not there (the third run's einat check outlasted its 3 s); `Router.module_requests`, which records who asked; the health check's test without the WAN.

  Verify: in the cloud's QEMU rig, the test fails with the image's scripts and passes with the fixed ones, and puts the kernel's loader back; `just check` and `just unit-test` pass.

## 3. Verification

- [x] 3.1 A dispatched run with `profile: ubsan` on the branch: both boards build, every suite runs, no compiler cache is saved, and nothing is pruned, signed or published. Run 49373393857 did so, and trapped nowhere but in the probe; it saved the emulator's cache, which no profile changes, as any run does that misses it.

  Verify: the run's jobs and the repository's caches after it; its traps, if any, fixed or recorded in `docs/undefined-behavior.md`.
