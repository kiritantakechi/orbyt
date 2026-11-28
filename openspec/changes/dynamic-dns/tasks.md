# Tasks

## 1. The stand-in and the tests (design D7, D8)

- [x] 1.1 Add the stand-in for Cloudflare's API: its store, `tests/orbyt_tests/sandbox/cloudflare.py` (the token, zones and records, the request log, the hold), and its daemon, `tests/orbyt_tests/sandbox/cloudflare_api.py` (zones, records, `PATCH` of a record's content, the token check); serve it as `api.cloudflare.com` among `orbyt_tests.sandbox.internet.SERVERS`, a daemon of the inet namespace (`orbyt_tests.sandbox.net`); unit tests in `tests/unit/` against a local instance.

  Verify: the unit tests pass, the provider's four calls answered as Cloudflare answers them and a wrong token refused; `just check` passes. Seen 2026-11-28: `unit/test_cloudflare.py`'s three tests pass in the sandbox, the Releases stand-in's beside them; `just check` passes.

- [ ] 1.2 Move the recorder of a program's arguments from `tests/ops/test_config_push.py` to the harness, for both suites.

  Verify: the push's secrets test passes on the emulator as before; `just check` passes.

- [ ] 1.3 Add `tests/services/test_dynamic_dns.py` with the scenarios of `services/dynamic-dns` (design D8), and the fixture that configures the two services with the test CA.

  Verify: `spec-coverage --change dynamic-dns` reports every scenario covered; run on the emulator before 3.x's patches, the tests of the token's secrecy and of the new token fail.

- [ ] 1.4 Extend "Secrets on the device" in `tests/ops/test_config_push.py`: the private repository the test pushes holds the Cloudflare token and a DDNS service; the token is in no sampled command line and `/etc/config/ddns` is root's alone.

  Verify: the ops suite's test passes once 3.x is in; `just check` passes.

## 2. The premises (design D3, D6)

- [x] 2.1 On the emulator, with the packages installed and the patches not yet applied: change a running service's token, run `reload_config`, and show whether the updater keeps running on the old token (its process start time unchanged, the stand-in's log with the old token).

  Verify: the outcome recorded here; if the updater does restart, D6's patch goes and design.md says so. Seen 2026-11-28 on the emulated R4S: both updaters ran on, their process ids unchanged twenty seconds after the token's change and `reload_config`, and asked the stand-in nothing; an updater reads its section once, as it starts. The premise holds, and D6's patch stays.

- [x] 2.2 On the emulator, both services running: bring `wan` up again (a redial), and show whether the AAAA service's updater still runs after the hotplug's `start wan4`.

  Verify: the outcome recorded here; the design says what was decided on it. Seen 2026-11-28: with both updaters running, `/etc/init.d/ddns start wan4` left both as they were, their process ids unchanged, and `stop wan4` took the A service's alone: rc.common defines a service by procd's `add`, not `set`, when a start names an instance. After `ifup wan` both ran again, each started by its own interface's event. The premise does not hold: D7 and its patch go.

- [x] 2.3 On the emulator: `/etc/config/ddns` keeps its mode through a uci commit, 0600 as installed and whatever a file was given otherwise.

  Verify: the outcome recorded here; D2's alternative and D3 say what was seen. Seen 2026-11-28: after a `uci commit`, a file made 0644 was 0644, one made 0600 was 0600 and one made 0640 was 0640; `/etc/config/ddns` was 0600 after the defaults' commit and after a batch's.

## 3. The image (design D1 to D6)

- [ ] 3.1 Select `ddns-scripts`, `ddns-scripts-cloudflare` and `luci-app-ddns` in `config/services.seed`, and add `files/etc/uci-defaults/93-orbyt-ddns`, which deletes the package's example services while they are the package's.

  Verify: the R4S builds; the image holds the three packages, LuCI's Simplified Chinese strings for the page, and an `/etc/config/ddns` with no service on first boot.

- [ ] 3.2 Patch ddns-scripts' functions: `urlencode` and the log's mask take the password from awk's environment (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`).

  Verify: "No process's arguments" finds the token in no recorded argument of awk or sed; without the patch it does.

- [ ] 3.3 Patch ddns-scripts' Cloudflare provider to pass curl its headers from a root-only file made just before each request and removed after it (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "No process's arguments" finds the token in no command line during the held request; without the patch, curl's has it.

- [ ] 3.4 Patch ddns-scripts' init script to declare `/etc/config/ddns` as its instances' file (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "A new token" passes on the emulator; without the patch it fails.

- [ ] 3.5 Add the secret `cloudflare.api_token` and `uci/ddns.uci.tmpl` (the two services, off) to `scripts/config-init.d`; describe DDNS in `docs/services.md` (records to create first, enabling the services) and the secret and template in `docs/ops.md`.

  Verify: `just config-init` on a scratch directory writes both, and a push of that repository passes its checks; `just check` passes.

- [ ] 3.6 Review the UB-indicative warnings the new packages bring to the image (curl, nghttp2 and ddns-scripts' other dependencies): a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on the image.

## 4. Verification

- [ ] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module on the emulated R6S.

  Verify: every test of 1.3 and 1.4 passes, and the suites' other tests with them.

- [ ] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change.

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
