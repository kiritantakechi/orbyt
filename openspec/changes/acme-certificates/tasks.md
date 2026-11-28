# Tasks

## 1. The sandbox and the tests (design D8, D9)

- [ ] 1.1 Grow the Cloudflare stand-in by what `dns_cf` uses: TXT records listed by name and content, created (`POST`) and deleted (`DELETE`), and an empty list for a name that is no zone (`tests/orbyt_tests/sandbox/cloudflare.py`, `cloudflare_api.py`); add its DNS, `tests/orbyt_tests/sandbox/cloudflare_dns.py`, a daemon of the inet namespace that answers A, AAAA and TXT from the store, and have the ISP's resolver forward the stand-in's zone to it (`orbyt_tests.sandbox.net`); unit tests in `tests/unit/` against local instances.

  Verify: the unit tests pass, `dns_cf`'s calls answered as Cloudflare answers them and a created record resolved over DNS; `just check` passes.

- [ ] 1.2 Add Pebble to the sandbox: the package in `flake.nix`, its configuration and its API's certificate from the sandbox's CA (`orbyt_tests.sandbox.internet`), a daemon of the inet namespace as `acme.example.net` validating over the ISP's resolver, and the tests' access to its root.

  Verify: in the sandbox, Pebble's directory answers over HTTPS with the test CA's certificate and its management interface gives its root.

- [ ] 1.3 Have the router trust the test CA in its bundle (`orbyt_tests.device.trust.trust_ca` appends it to `/etc/ssl/certs/ca-certificates.crt`), and take `cacert` out of dynamic DNS's tests.

  Verify: `services/test_dynamic_dns.py` passes on the emulator without the option.

- [ ] 1.4 Add a TLS probe to `orbyt_tests.sandbox.netprobe`: connect to an address by a name, verify the chain against a given root and the name, and report the certificate's serial and the status of a `GET`.

  Verify: its unit test passes against a local server with the sandbox CA's certificate, and fails the handshake against another root.

- [ ] 1.5 Add `tests/services/test_certificates.py` with the scenarios of `services/certificates` (design D9), and the fixture that configures the certificate, the web server and the LAN's record.

  Verify: `spec-coverage --change acme-certificates` reports every scenario covered; run on the emulator before 3.x's patches, the tests the premises of section 2 name fail.

- [ ] 1.6 Extend "Secrets on the device" in `tests/ops/test_config_push.py`: the private repository the test pushes holds the certificate's template, filled in; the token is on no sampled command line while it is issued.

  Verify: the ops suite's test passes once 3.x is in; `just check` passes.

## 2. The premises (design D4 to D8)

- [ ] 2.1 On the emulator, with the packages installed and nothing configured: show what uhttpd does at the first boot now that openssl-util is in the image (a self-signed pair at `/etc/uhttpd.crt`, HTTPS on 443, or neither).

  Verify: the outcome recorded here; D4 and the spec's "Before the certificate is issued" say what was seen and decided.

- [ ] 2.2 On the emulator: configure uhttpd for the certificate's links before the first issuance, reload, then issue; show whether uhttpd's self-signed pair stands at the links' place and keeps the issued certificate out.

  Verify: the outcome recorded here; if the links are made as they should be, D6's patch goes and design.md says so.

- [ ] 2.3 On the emulator: with uhttpd configured for the links and no pair in their place, issue; show whether uhttpd serves the certificate without a reload by hand.

  Verify: the outcome recorded here; if it does, D7's patch goes and design.md says so.

- [ ] 2.4 On the emulator, during an issuance with the stand-in holding a response: show the token in curl's command line, and the modes of the files that hold it afterwards (`grep -rl` under `/etc`); with `debug` 1, whether `logread` holds it.

  Verify: the outcome recorded here; D5 and the spec's secrecy scenarios follow what was seen, a file or log line that holds the token readable by others getting its own decision.

- [ ] 2.5 On the emulator: issue without `dns_wait`, and show what acme.sh's own check of the record does with no public DNS-over-HTTPS resolver in reach.

  Verify: the outcome recorded here; D8 says why the tests set `dns_wait`, or the option goes from them.

- [ ] 2.6 On the emulator: with `days` set short and the router's clock past the renewal time, show that `/etc/init.d/acme renew` renews, and that it asks the CA for nothing before.

  Verify: the outcome recorded here; D9's renewal tests follow it.

## 3. The image (design D1 to D7)

- [ ] 3.1 Select `acme-acmesh`, `acme-acmesh-dnsapi` and `luci-app-acme` in `config/services.seed`, and add `files/etc/uci-defaults/94-orbyt-acme`, which deletes the package's example certificates while they are the package's.

  Verify: the R4S builds; the image holds the three packages, LuCI's Simplified Chinese strings for the page, and an `/etc/config/acme` with no certificate on first boot.

- [ ] 3.2 Patch acme.sh to hand curl and wget their request headers in a file only root reads (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`).

  Verify: "No process's arguments" passes with curl and with wget; without the patch it fails.

- [ ] 3.3 If premise 2.2 holds: patch the wrapper's `link_certs` to replace what stands at a link's place (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Served once issued" passes with the web server configured before the issuance; without the patch it fails.

- [ ] 3.4 If premise 2.3 holds: patch uhttpd's init script to reload on `acme.issue` (`patches/openwrt/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Served once issued" passes without a reload by hand; without the patch it fails.

- [ ] 3.5 Add `uci/acme.uci.tmpl` (the certificate, off) to `scripts/config-init.d`; describe certificates in `docs/services.md` (the token's permission, naming the certificate, the web server's and the LAN record's templates, renewal) and the template in `docs/ops.md`.

  Verify: `just config-init` on a scratch directory writes it, and a push of that repository passes its checks; `just check` passes.

- [ ] 3.6 Review the UB-indicative warnings the new packages bring to the image (openssl-util, wget-ssl, socat and their dependencies): a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images.

## 4. Verification

- [ ] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module with the register's tests on the emulated R6S.

  Verify: every test of 1.5 and 1.6 passes, and the suites' other tests with them.

- [ ] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change.

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
