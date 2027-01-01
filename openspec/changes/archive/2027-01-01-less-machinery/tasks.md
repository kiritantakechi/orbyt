# Tasks

## 1. A daemon's run (design D1)

- [x] 1.1 Reduce `orbyt_run` to the setup, the signals, and the removal, and let `service_stopped` of `sing-box` and `einat` remove what a killed daemon leaves.
- [x] 1.2 Cover `@spec("network/transparent-proxy", "Fall back to direct when stopped", "sing-box that does not end")`.

  Verify: `just unit-test unit/test_orbyt_run.py` passes, and so does the `sing-box-datapath` suite.

## 2. The local repository (design D2, D3)

- [x] 2.1 Download by `curl`, the manifest first, and unpack only what it lists.
- [x] 2.2 Move openwrt patch 0054 to `docs/upstream/` and number the ones after it anew.
- [x] 2.3 Cover `@spec("release/device-sync", "Nothing downloaded beside the manifest's files", "Package archive that carries more than packages")`.

  Verify: `just patch` applies every series, and the `sync` and `release` suites pass.

## 3. Pages (design D4)

- [x] 3.1 Write each color of the theme in both shades, and drop what only served older browsers and Lua pages.
- [x] 3.2 Read the running system on the Release updates page from `procd`.

  Verify: `just check` passes, and so do the tests of `firmware/web-theme`, `network/qos`, and `release/device-sync`'s page.

## 4. Pods and shared files (design D5)

- [x] 4.1 Read a declaration's images by `images.awk`, with a unit test of the places where `image:` is no container's.
- [x] 4.2 Keep one library of the slots' functions, and install the packages' files as they stand in the repository.

  Verify: `just unit-test` passes with the new case of `test_containers.py`.

## 5. Verification

- [x] 5.1 Pass CI on the pull request branch across `check` and every system-test suite on both boards, and record the passing workflow run number (PR #99: `build` run `#53007260704`).

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
