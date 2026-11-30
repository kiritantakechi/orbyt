# Tasks

## 1. The stand-in and the tests (design D7, D8)

- [x] 1.1 Add the stand-in for Cloudflare's API: its store, `tests/orbyt_tests/sandbox/cloudflare.py` (the token, zones and records, the request log, the hold), and its daemon, `tests/orbyt_tests/sandbox/cloudflare_api.py` (zones, records, `PATCH` of a record's content, the token check); serve it as `api.cloudflare.com` among `orbyt_tests.sandbox.internet.SERVERS`, a daemon of the inet namespace (`orbyt_tests.sandbox.net`); unit tests in `tests/unit/` against a local instance.

  Verify: the unit tests pass, the provider's four calls answered as Cloudflare answers them and a wrong token refused; `just check` passes. Seen 2026-11-28: `unit/test_cloudflare.py`'s three tests pass in the sandbox, the Releases stand-in's beside them; `just check` passes.

- [x] 1.2 Move the recorder of a program's arguments from `tests/ops/test_config_push.py` to the harness, for both suites.

  Verify: the push's secrets test passes on the emulator as before; `just check` passes. Seen 2026-11-28: `orbyt_tests.device.arguments.recorded` serves both modules; in the emulated R4S's run of 2026-11-28 (`ops/test_config_push.py`, `services/test_dynamic_dns.py` and the register's tests: 40 passed, 2 skipped, the ubsan build's; the Mac's load 4.6 on average, 7.3 at most) the push's 25 tests pass, the secrets test among them.

- [x] 1.3 Add `tests/services/test_dynamic_dns.py` with the scenarios of `services/dynamic-dns` (design D8), and the fixture that configures the two services with the test CA.

  Verify: `spec-coverage --change dynamic-dns` reports every scenario covered; run on the emulator before 3.x's patches, the tests of the token's secrecy and of the new token fail. Seen 2026-11-28: spec-coverage counts every scenario of the change covered (0 missing); on the image without 3.x's patches 8 tests passed and 2 failed, "No process's arguments" and "A new token"; with them all 10 pass. The fixture writes the skeleton's own template, filled in as an operator does (`orbyt_tests.services.ddns.named`), so the services the tests run are the ones the push writes.

- [x] 1.4 Extend "Secrets on the device" in `tests/ops/test_config_push.py`: the private repository the test pushes holds the Cloudflare token and a DDNS service; the token is in no sampled command line and `/etc/config/ddns` is root's alone.

  Verify: the ops suite's test passes once 3.x is in; `just check` passes. Seen 2026-11-28: the test's repository holds the token and the skeleton's template with its records named and its services on; "Secrets on the device" passes with the patched image, `/etc/config/ddns` 0600 and the token in no sampled command line.

## 2. The premises (design D3, D6)

- [x] 2.1 On the emulator, with the packages installed and the patches not yet applied: change a running service's token, run `reload_config`, and show whether the updater keeps running on the old token (its process start time unchanged, the stand-in's log with the old token).

  Verify: the outcome recorded here; if the updater does restart, D6's patch goes and design.md says so. Seen 2026-11-28 on the emulated R4S: both updaters ran on, their process ids unchanged twenty seconds after the token's change and `reload_config`, and asked the stand-in nothing; an updater reads its section once, as it starts. The premise holds, and D6's patch stays.

- [x] 2.2 On the emulator, both services running: bring `wan` up again (a redial), and show whether the AAAA service's updater still runs after the hotplug's `start wan4`.

  Verify: the outcome recorded here; the design says what was decided on it. Seen 2026-11-28: with both updaters running, `/etc/init.d/ddns start wan4` left both as they were, their process ids unchanged, and `stop wan4` took the A service's alone: rc.common defines a service by procd's `add`, not `set`, when a start names an instance. After `ifup wan` both ran again, each started by its own interface's event. The premise does not hold: D7 and its patch go.

- [x] 2.3 On the emulator: `/etc/config/ddns` keeps its mode through a uci commit, 0600 as installed and whatever a file was given otherwise.

  Verify: the outcome recorded here; D2's alternative and D3 say what was seen. Seen 2026-11-28: after a `uci commit`, a file made 0644 was 0644, one made 0600 was 0600 and one made 0640 was 0640; `/etc/config/ddns` was 0600 after the defaults' commit and after a batch's.

## 3. The image (design D1 to D6)

- [x] 3.1 Select `ddns-scripts`, `ddns-scripts-cloudflare` and `luci-app-ddns` in `config/services.seed`, and add `files/etc/uci-defaults/93-orbyt-ddns`, which deletes the package's example services while they are the package's.

  Verify: the R4S builds; the image holds the three packages, LuCI's Simplified Chinese strings for the page, and an `/etc/config/ddns` with no service on first boot. Seen 2026-11-28: the R4S image's manifest lists ddns-scripts, ddns-scripts-services, ddns-scripts-cloudflare, luci-app-ddns and luci-i18n-ddns-zh-cn, with curl, libcurl4, libnghttp2-14, resolveip and ip-tiny, which ddns-scripts' `ip` brings (D1); "A fresh install" passes on its first boot. The build first stopped at the image's logs, "no package metadata for libnghttp2-14": `scripts/lib/image-logs.awk` took no package whose name ends in a digit, which OpenWrt writes with a dash before its ABI version; fixed with its unit test (6bf6936).

- [x] 3.2 Patch ddns-scripts' functions: `urlencode` and the log's mask take the password from awk's environment (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`).

  Verify: "No process's arguments" finds the token in no recorded argument of awk or sed; without the patch it does. Seen 2026-11-28 on the emulated R4S: on the image without the patches the test failed at awk's recorded arguments, the token in `-v str=`; with `patches/packages/0019` it passes.

- [x] 3.3 Patch ddns-scripts' Cloudflare provider to pass curl its headers from a root-only file made just before each request and removed after it (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "No process's arguments" finds the token in no command line during the held request; without the patch, curl's has it. Seen 2026-11-28: on the image without the patches the token was on curl's command line, in its `Authorization: Bearer` header, while the stand-in held the request; with `patches/packages/0020` the line names the header file and the test passes.

- [x] 3.4 Patch ddns-scripts' init script to declare `/etc/config/ddns` as its instances' file (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "A new token" passes on the emulator; without the patch it fails. Seen 2026-11-28: without the patch no request carried the new token within 60 s of `reload_config` (premise 2.1); with `patches/packages/0021` the test passes.

- [x] 3.5 Add the secret `cloudflare.api_token` and `uci/ddns.uci.tmpl` (the two services, off) to `scripts/config-init.d`; describe DDNS in `docs/services.md` (records to create first, enabling the services) and the secret and template in `docs/ops.md`.

  Verify: `just config-init` on a scratch directory writes both, and a push of that repository passes its checks; `just check` passes. Seen 2026-11-28: the push test's repository is config-init's, with the new secret and template, and its push passes (1.4).

- [x] 3.6 Review the UB-indicative warnings the new packages bring to the image (curl, nghttp2 and ddns-scripts' other dependencies): a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on the image. Seen 2026-11-28: curl, nghttp2 and ddns-scripts bring none; `ip-tiny`, which ddns-scripts' `ip` brings (D1), brings four, `-Wstringop-overflow` at `addattr_l`'s copy in `do_show_or_flush`, `ipaddr_modify`, `iproute_flush` and `iproute_list_flush_or_save`: each writes into a request whose header is its first member, bounded by the request's size, as the three of `bridge` reviewed before; reviewed in the register, no undefined behavior among them. The R6S's report first named the same file `iproute2-tctiny/iproute2-7.3.0/lib/libnetlink.c`: under LTO an object names its files from the directory it was compiled in, the compiler cache handed the `ip` variant's build the object the `tc` variant's had made, and the link's diagnostics named the file there, so a report read differently with the cache's state. `scripts/lib/ub-warnings.awk` now reads a file named through another build directory of its source as in its own, with a unit test; over every log of the build the old and the new program differ in that package's alone. The register's tests pass on both boards' images.

## 4. Verification

- [x] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module on the emulated R6S.

  Verify: every test of 1.3 and 1.4 passes, and the suites' other tests with them. Seen 2026-11-28: the emulated R4S's services and ops suites pass, 64 tests in 49 minutes (containers 12, dynamic DNS 10, file sharing 8, monitoring 4, VPN 5, the push 25), each run gated on a quiet Mac, its load 5.6 on average and 11.5 at most during the suites; the emulated R6S, its image built the same day, passes the new module and the register's tests, 15 passed and 2 skipped (the ubsan build's), the load 4.7 on average; the unit tests pass in the sandbox, 197.

- [x] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change. Seen: the stack's run on main at 811edcf (build 46311665624, 2026-11-30) failed the R4S's `services` job alone, in dynamic DNS's test of a redial, of a cause in ddns-scripts (dynamic-dns-ifup); main's run at 38456a2 with that change (build 46363563789, check 46363563812, 2026-11-30) is the release verification: every job passed on both boards, the upgrade drill included (`docs/ci.md`).

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
