# Tasks

## 1. The LuCI apps' library (design D1, D2, D3)

- [x] 1.1 `feed/luci/luci-lib-page`: `page.js`, `ucode/page.uc`, the catalogue; the four apps' views and backends on it, their own copies gone.
- [x] 1.2 `tests/firmware/test_web_pages.py`: the library's package beside the apps', its catalogue, its use by each app.
- [x] 1.3 The pages in a browser again, `tests/verified-elsewhere.toml`; `docs/conventions.md`, LuCI apps.

  Verify: `just check`; the tests of `test_web_pages.py` that need no build; on an emulated router, each page in both themes, light and dark, at a desktop's and a phone's width, and each kind of failure shown.

## 2. The proxy's backends (design D4)

- [x] 2.1 `/lib/functions/orbyt-proxy-backend.sh`; honk's and sing-box's init scripts on it; `orbyt-proxy` depends on what it runs.
- [x] 2.2 `orbyt-terminal` selects uhttpd.

  Verify: `just check`; `make defconfig` reports no recursive dependency; the suite `proxy` against each backend.

## 3. The router side of the push (design D5)

- [x] 3.1 `scripts/config-push.d/device.uc`: `SERVICES`, `uci_service()`, one `apply`.

  Verify: the same answers from the old and the new program for each command on an emulated router; the suite `ops`.

## 4. The scripts and the checks (design D6, D7)

- [x] 4.1 `usage`, `require_tree`, `require_sources`, `makefile_value`, `write_checksums`, `manifest_verify` and the module `audit`; every script on them; `build.sh` in six functions.
- [x] 4.2 `orbyt_tests.model.checks` and `code-check`; `scripts/check.sh` without a check's code.
- [x] 4.3 `docs/conventions.md`: the modules' table, `usage`, `code-check`.

  Verify: `just check`; `just unit-test`; the release, build and quality tests that need no build; the firmware jobs in CI.

## 5. orbyt-proxy (design D8)

- [x] 5.1 `word.rs`, `text.rs`, `model/check.rs`, `model/dns_address.rs`, `honk/section.rs`, `sing_box/object.rs`, `vmess.rs`; every caller on them.

  Verify: `cargo test`, `cargo clippy --all-targets`, `cargo fmt --check`; the old and the new program render the same configurations from the same models and copies.

## 6. The web UIs' pnpm (design D9)

- [x] 6.1 `feed/devel/pnpm.mk`; doona's and sing-box-dashboard's makefiles on it.

  Verify: both packages' builds in CI, whose web UIs the suite `proxy` opens, each with its backend.

## 7. Verification

- [x] 7.1 CI on the branch: every suite passes on both boards, with the host stage built anew.

  Seen: build 51315812145 on 3d4ed4e (2026-12-23), every suite and both drills, each job on its first attempt. The host stage was built anew in build 51227339648 on 1e22078 (2026-12-23), whose toolchain it took.
