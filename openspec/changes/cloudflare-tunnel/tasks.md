# Tasks

## 1. The sandbox and the tests (design D7, D8)

- [ ] 1.1 Add the stand-in for Cloudflare's edge: its store and daemon, `tests/orbyt_tests/sandbox/cloudflare_edge.py` (UDP and TCP at the edge's port on its addresses, each contact recorded with the peer's address, the transport and the first packet's protocol), among the inet namespace's daemons (`orbyt_tests.sandbox.net`), and the edge's SRV and address records in the ISP's resolver; unit tests in `tests/unit/` against a local instance.

  Verify: the unit tests pass: the SRV records resolve through the resolver, and a QUIC Initial and a TLS ClientHello sent to the stand-in are recorded with their peer; `just check` passes.

- [ ] 1.2 Add `tests/services/test_cloudflare_tunnel.py` with the scenarios of `services/cloudflare-tunnel` (design D8), and the fixture that configures the tunnel as the push's template does.

  Verify: `spec-coverage --change cloudflare-tunnel` reports every scenario covered; the tests pass on the image with 3.x's patches, whose absence section 2 showed on the image without them.

- [ ] 1.3 Extend "Secrets on the device" in `tests/ops/test_config_push.py`: the private repository the test pushes holds the tunnel's token and template, on; the token is on no sampled command line.

  Verify: the ops suite's test passes once 3.x is in; `just check` passes.

## 2. The premises (design D1, D3 to D5)

- [ ] 2.1 Build the R4S with the two packages selected and no patch: record the program's size in the image, the image's growth, and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.6 follow it.

- [ ] 2.2 On the emulator, the tunnel configured with a token and enabled: show the token in the connector's command line; the files that hold it and their modes (`grep -rl` under `/etc`, `/tmp`, `/var`); with `loglevel` debug, whether the system log or the log file holds it; and, with the token moved to the instance's environment by hand, that a changed token and `reload_config` replace the instance.

  Verify: the outcome recorded here; D3, D4 and the spec's secrecy scenarios follow what was seen, a file or log line that holds the token readable by others getting its own decision.

- [ ] 2.3 On the emulator, the connector running with the package's log file and the edge not answering: measure the file's growth over ten minutes, and show what LuCI's log page's source (`ubus call file read`) gives for a file beyond rpcd's limit.

  Verify: the outcome recorded here; if the file is bounded or read at any size, D5's patches go and design.md says so.

- [ ] 2.4 On the emulator: show which transport and names the connector dials with (the stand-in's store under `protocol` `auto`), and what it does when the SRV lookup is refused (the fallback's wait).

  Verify: the outcome recorded here; D7's stand-in and the tests' timeouts follow it.

## 3. The image (design D1 to D6)

- [ ] 3.1 Select `cloudflared` and `luci-app-cloudflared` in `config/services.seed`.

  Verify: the R4S builds; the image holds the two packages and LuCI's Simplified Chinese strings for the page, and "A fresh install" passes on its first boot.

- [ ] 3.2 Patch cloudflared's init script to give the token in the instance's environment (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`).

  Verify: "No process's arguments" and "A new token" pass; without the patch the token is on the command line (2.2).

- [ ] 3.3 Patch cloudflared's configuration to name no log file (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Logged to the system log" passes; without the patch the file grows (2.3).

- [ ] 3.4 Patch luci-app-cloudflared's log page to show the system log's lines of the connector, its ACL reading the log (`patches/luci/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "The page and its log" passes, and the page shows the connector's lines in a browser on the emulated router.

- [ ] 3.5 Add the secret `cloudflare.tunnel_token` and `uci/cloudflared.uci.tmpl` (the tunnel, off) to `scripts/config-init.d`; describe the tunnel in `docs/services.md` (making it in the dashboard, its hostnames and Access, the token, what the router runs, checking it) and the secret and template in `docs/ops.md`.

  Verify: `just config-init` on a scratch directory writes both, and a push of that repository passes its checks; `just check` passes.

- [ ] 3.6 Review the UB-indicative warnings the new packages bring to the image: a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images.

## 4. Verification

- [ ] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module with the register's tests on the emulated R6S.

  Verify: every test of 1.2 and 1.3 passes, and the suites' other tests with them.

- [ ] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change.

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
