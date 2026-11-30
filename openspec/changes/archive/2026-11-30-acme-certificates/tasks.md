# Tasks

## 1. The sandbox and the tests (design D8, D9)

- [x] 1.1 Grow the Cloudflare stand-in by what `dns_cf` uses: TXT records listed by name and content, created (`POST`) and deleted (`DELETE`), and an empty list for a name that is no zone (`tests/orbyt_tests/sandbox/cloudflare.py`, `cloudflare_api.py`); add its DNS, `tests/orbyt_tests/sandbox/cloudflare_dns.py`, a daemon of the inet namespace that answers A, AAAA and TXT from the store, and have the ISP's resolver forward the stand-in's zone to it (`orbyt_tests.sandbox.net`); unit tests in `tests/unit/` against local instances.

  Verify: the unit tests pass, `dns_cf`'s calls answered as Cloudflare answers them and a created record resolved over DNS; `just check` passes. Seen 2026-11-28: `unit/test_cloudflare.py`'s seven tests pass in the sandbox, among them a TXT record created, listed by name and content, resolved through the ISP's resolver and deleted, a name that is no zone answered with an empty list, the zone's A and AAAA records resolved at the stand-in and through the resolver, and a long TXT record sent in strings; `just check` passes.

- [x] 1.2 Add Pebble to the sandbox: the package in `flake.nix`, its configuration and its API's certificate from the sandbox's CA (`orbyt_tests.sandbox.internet`), a daemon of the inet namespace as `acme.example.net` validating over the ISP's resolver, and the tests' access to its root.

  Verify: in the sandbox, Pebble's directory answers over HTTPS with the test CA's certificate and its management interface gives its root. Seen 2026-11-28: Pebble 2.6.0 runs in the inet namespace as `acme.example.net`, its API's certificate from the sandbox's CA; in the certificates module the router, which trusts that CA alone beside its bundle, reads the directory over HTTPS and is issued a certificate, which the tests verify against the root the management interface gives (`orbyt_tests.sandbox.acme`).

- [x] 1.3 Have the router trust the test CA in its bundle (`orbyt_tests.device.trust.trust_ca` appends it to `/etc/ssl/certs/ca-certificates.crt`), and take `cacert` out of dynamic DNS's tests.

  Verify: `services/test_dynamic_dns.py` passes on the emulator without the option. Seen 2026-11-28: the services carry no `cacert`; in the emulated R4S's run of 2026-11-28 (the services and ops suites, the register's tests, the patch series' and the unit tests: 286 passed, 2 skipped, the ubsan build's, and 1 failed, 4.1's; the Mac's load 6.1 on average, 11.9 at most) the module's 10 tests pass.

- [x] 1.4 Add a TLS probe to `orbyt_tests.sandbox.netprobe`: connect to an address by a name, verify the chain against a given root and the name, and report the certificate's serial and the status of a `GET`.

  Verify: its unit test passes against a local server with the sandbox CA's certificate, and fails the handshake against another root. Seen 2026-11-28: `unit/test_net.py::test_the_tls_probe_verifies_against_a_root_and_a_name` passes in the sandbox: the probe verifies a stand-in's certificate against the sandbox CA's root and its name, reports the serial and the status, and reports the handshake's failure against another root and against another name.

- [x] 1.5 Add `tests/services/test_certificates.py` with the scenarios of `services/certificates` (design D9), and the fixture that configures the certificate, the web server and the LAN's record.

  Verify: `spec-coverage --change acme-certificates` reports every scenario covered; the tests pass on the image with 3.x's patches, whose absence section 2 showed on the image without them. Seen 2026-11-28: spec-coverage counts every scenario of the change covered (0 missing); on the image with 3.x's patches the module's 11 tests pass. Its first run there failed "Issued once configured" at the test's own comparison of the keys, which asked openssl for the public key of a public key; the test now compares the certificate's public key with the private key's.

- [x] 1.6 Extend "Secrets on the device" in `tests/ops/test_config_push.py`: the private repository the test pushes holds the certificate's template, filled in; the token is on no sampled command line while it is issued.

  Verify: the ops suite's test passes once 3.x is in; `just check` passes. Seen 2026-11-28: the test's repository holds the certificate's template with its name and the test CA's directory, on; the push's fixture waits for the first issuance, and "Secrets on the device" pushes another token, has the certificate issued anew within the sampled window, and finds both configurations root's alone, the new token in a `POST` at the stand-in and on no sampled command line. The push's 25 tests pass on the emulated R4S.

## 2. The premises (design D4 to D8)

- [x] 2.1 On the emulator, with the packages installed and nothing configured: show what uhttpd does at the first boot now that openssl-util is in the image (a self-signed pair at `/etc/uhttpd.crt`, HTTPS on 443, or neither).

  Verify: the outcome recorded here; D4 and the spec's "Before the certificate is issued" say what was seen and decided. Seen 2026-11-28 on the emulated R4S: after the first boot `/etc/uhttpd.crt` and `.key` hold a self-signed pair (CN=Orbyt, 397 days) and uhttpd listens on 80 and 443. The image keeps upstream's behavior (D4), and the scenario says what answers over HTTPS then.

- [x] 2.2 On the emulator: configure uhttpd for the certificate's links before the first issuance, reload, then issue; show whether uhttpd's self-signed pair stands at the links' place and keeps the issued certificate out.

  Verify: the outcome recorded here; if the links are made as they should be, D6's patch goes and design.md says so. Seen 2026-11-28 on the emulated R4S: a reload with `cert` and `key` at the links left a self-signed pair there, regular files; the issuance then made the three other links and left those two, and uhttpd served the self-signed pair on. The premise holds, and D6's patch stays.

- [x] 2.3 On the emulator: with uhttpd configured for the links and no pair in their place, issue; show whether uhttpd serves the certificate without a reload by hand.

  Verify: the outcome recorded here; if it does, D7's patch goes and design.md says so. Seen 2026-11-28 on the emulated R4S: with nothing at the links' place the issuance made all five links, and uhttpd, its process unchanged, served the pair it had loaded until `/etc/init.d/uhttpd reload`, after which it served Pebble's certificate. The premise holds, and D7's patch stays.

- [x] 2.4 On the emulator, during an issuance with the stand-in holding a response: show the token in curl's command line, and the modes of the files that hold it afterwards (`grep -rl` under `/etc`); with `debug` 1, whether `logread` holds it.

  Verify: the outcome recorded here; D5 and the spec's secrecy scenarios follow what was seen, a file or log line that holds the token readable by others getting its own decision. Seen 2026-11-28 on the emulated R4S: with the stand-in holding its answer, curl ran as `curl ... -H Content-Type: application/json -H Authorization: Bearer <token> ...`. Afterwards the token was in `/etc/config/acme` and `/etc/acme/account.conf`, both 0600 and root's, and nowhere else under `/etc`, `/tmp` or `/var`; with `debug` 1, `logread` did not hold it. D5's patch stays; no file or log line needs a decision.

- [x] 2.5 On the emulator: issue without `dns_wait`, and show what acme.sh's own check of the record does with no public DNS-over-HTTPS resolver in reach.

  Verify: the outcome recorded here; D8 says why the tests set `dns_wait`, or the option goes from them. Seen 2026-11-28 on the emulated R4S: without `dns_wait`, acme.sh created the record and then asked `cloudflare-dns.com` for it every ten seconds ("Not valid yet, let's wait for 10 seconds"), never reaching the validation; aborted after two minutes. With `dns_wait` 2 the issuance took 84 s. The tests keep the option (D8).

- [x] 2.6 On the emulator: with `days` set short and the router's clock past the renewal time, show that `/etc/init.d/acme renew` renews, and that it asks the CA for nothing before.

  Verify: the outcome recorded here; D9's renewal tests follow it. Seen 2026-11-28 on the emulated R4S: a `renew` with nothing due read Pebble's directory and its renewal information, asked the stand-in for nothing, and left the certificate. `days` 1 did not move the renewal time: acme.sh recorded `Le_NextRenewTime` two thirds into the certificate's five years, from Pebble's renewal information, past the sandbox CA's thirty days. Pebble's certificates now last six days (D8), and the renewal test sets the clock by the recorded time (D9); that a due certificate is renewed is the test's to show.

## 3. The image (design D1 to D7)

- [x] 3.1 Select `acme-acmesh`, `acme-acmesh-dnsapi` and `luci-app-acme` in `config/services.seed`, and add `files/etc/uci-defaults/94-orbyt-acme`, which deletes the package's example certificates while they are the package's.

  Verify: the R4S builds; the image holds the three packages, LuCI's Simplified Chinese strings for the page, and an `/etc/config/acme` with no certificate on first boot. Seen 2026-11-28: the R4S image's manifest lists acme-acmesh, acme-acmesh-dnsapi, acme-common, luci-app-acme and luci-i18n-acme-zh-cn, with what they bring: openssl-util and libopenssl-conf, socat, and wget-ssl, which takes `wget` from uclient-fetch (curl and ca-bundle were in the image). "A fresh install" passes on its first boot, and "An upgrade that brings certificates" shows the defaults delete the package's two examples and leave one an operator gave a name of their own.

- [x] 3.2 Patch acme.sh to hand curl its request headers in a file only root reads (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`).

  Verify: "No process's arguments" passes; without the patch the token is on curl's command line (2.4). Seen 2026-11-28 on the emulated R4S: with `patches/packages/0022`, while the stand-in held its answer during an issuance, curl's recorded arguments named the header file (`-H @...`) and no command line held the token; "No process's arguments" passes.

- [x] 3.3 Patch the wrapper's `link_certs` to replace what stands at a link's place (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Served once issued" passes with the web server configured before the issuance; without the patch the self-signed pair stays (2.2). Seen 2026-11-28 on the emulated R4S: the module's fixture configures uhttpd for the links before the certificate, so a self-signed pair stands at their place when the issuance comes; with `patches/packages/0023` the links replace it and "Served once issued" passes.

- [x] 3.4 Patch uhttpd's init script to reload on `acme.issue` (`patches/openwrt/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Served once issued" passes without a reload by hand; without the patch uhttpd serves what it had (2.3). Seen 2026-11-28 on the emulated R4S: with `patches/openwrt/0057` a LAN client is served Pebble's certificate within the test's 60 s of the issuance, no reload between; "Served once issued" and, for a renewal, "A certificate due for renewal" pass.

- [x] 3.5 Add `uci/acme.uci.tmpl` (the certificate, off) to `scripts/config-init.d`; describe certificates in `docs/services.md` (the token's permission, naming the certificate, the web server's and the LAN record's templates, renewal) and the template in `docs/ops.md`.

  Verify: `just config-init` on a scratch directory writes it, and a push of that repository passes its checks; `just check` passes. Seen 2026-11-28: the push test's repository is config-init's, with the new template, and its push passes (1.6); `just check` passes. The template makes the certificate anew at each push (`set`, `delete`, `set`), so that its lists are the template's and a dry run prints nothing.

- [x] 3.6 Review the UB-indicative warnings the new packages bring to the image (openssl-util, wget-ssl, socat and their dependencies): a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images. Seen 2026-11-28: the packages bring three to the image, 49 in all. socat's, `-Warray-bounds` in `xioopen_tun`, is a write past a `struct ifreq` on the stack for `pf=ip6` and other families: patched (`patches/packages/0024`, `docs/patches.md`), and gone from the build. wget's two are its gnulib's, `-Wmaybe-uninitialized` for `str` in `internal_fnwmatch` and for `w` in `quotearg_buffer_restyled`, each read only on paths that stored it: reviewed in the register, with the full diagnostics and the source read. openssl-util, acme.sh and the wrapper bring none. The register's tests pass on both boards' images, each report its register's and none stale.

## 4. Verification

- [x] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module with the register's tests on the emulated R6S.

  Verify: every test of 1.5 and 1.6 passes, and the suites' other tests with them. Seen 2026-11-28: the emulated R4S's services and ops suites, the register's tests, the patch series' and the unit tests ran in one, 289 tests in 65 minutes: 286 passed, 2 skipped (the ubsan build's) and 1 failed, services/vpn's "Remote device connects", whose search of the image's `/etc` for `private_key` found the option of that name in OpenSSL's own configuration, new in the image; the test now reads `/etc/config`, where a key would be, and the module's 5 tests pass on both boards. Certificates 11, containers 12, dynamic DNS 10, file sharing 8, monitoring 4, the push 25; each run gated on a quiet Mac, its load 6.1 on average and 11.9 at most during the suites. The emulated R6S, its image built the same day, passes the new module, services/vpn and the register's tests, 21 passed and 2 skipped (the ubsan build's), the load 5.4 on average and 7.2 at most.

- [x] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change. Seen: the stack's run on main at 811edcf (build 46311665624, 2026-11-30) failed the R4S's `services` job alone, in dynamic DNS's test of a redial, of a cause in ddns-scripts (dynamic-dns-ifup); main's run at 38456a2 with that change (build 46363563789, check 46363563812, 2026-11-30) is the release verification: every job passed on both boards, the upgrade drill included (`docs/ci.md`).

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
