# Tasks

## 1. The sandbox and the tests (design D8, D9)

- [x] 1.1 Add the stand-in for Cloudflare's edge: its store and daemon, `tests/orbyt_tests/sandbox/cloudflare_edge.py` (UDP and TCP at the edge's port on its addresses, each contact recorded with the peer's address, the transport and the first packet's protocol), among the inet namespace's daemons (`orbyt_tests.sandbox.net`), and the edge's SRV and address records in the ISP's resolver; unit tests in `tests/unit/` against a local instance.

  Verify: the unit tests pass: the SRV records resolve through the resolver, and a QUIC Initial and a TLS ClientHello sent to the stand-in are recorded with their peer; `just check` passes. Seen 2026-11-28: `unit/test_cloudflare_edge.py`'s four tests pass in the sandbox: a ClientHello's server name and a QUIC long header's version read from their bytes, the SRV records and the two names resolved through the ISP's resolver (the probe's `resolve` now reads SRV records), and a datagram and a TLS client's ClientHello recorded with their peer and the address dialed; 45 tests with the probe's, the network's and the API stand-in's beside them; `just check` passes.

- [x] 1.2 Add `tests/services/test_cloudflare_tunnel.py` with the scenarios of `services/cloudflare-tunnel` (design D9), and the fixture that configures the tunnel as the push's template does.

  Verify: `spec-coverage --change cloudflare-tunnel` reports every scenario covered; the tests pass on the image with 3.x's patches, whose absence section 2 showed on the image without them. Seen 2026-11-28: the module's eleven tests pass on the emulated R4S with 3.x's image; `just check`'s spec-coverage counts 401 scenarios covered and none missing, this change's eleven among them. The first run on the patched image failed two tests by the tests' own faults, since corrected: `grep -r` over `/var` ends with an error at its sockets and dangling links (the test reads `/etc` and `/tmp`, where `/var` points), and `ubus call log read` gives nothing for `"lines": 0` (the test asks for 1000 lines, as LuCI's view does).

- [x] 1.3 Extend "Secrets on the device" in `tests/ops/test_config_push.py`: the private repository the test pushes holds the tunnel's token and template, on; the token is on no sampled command line.

  Verify: the ops suite's test passes once 3.x is in; `just check` passes. Seen 2026-11-28: the push's repository holds the token and the tunnel's template, on; a pushed second token gives a connector other than the first push's, with that token in its environment, the configuration root's alone, and the token on no command line sampled through the push. The ops suite's 25 tests pass on the emulated R4S (4.1); `just check` passes.

## 2. The premises (design D1, D3 to D6)

- [x] 2.1 Build the R4S with the two packages selected and no patch: record the program's size in the image, the image's growth, and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.7 follow it. Seen 2026-11-28: the R4S builds with the two packages; `cloudflared` is 24.5 MiB in the root filesystem, the sysupgrade archive grows from 63.0 to 69.8 MB and the factory image from 128.6 to 142.2 MB; the image holds cloudflared 2026.10.7, luci-app-cloudflared and luci-i18n-cloudflared-zh-cn. The build's report stays at 49 warnings: the packages bring none (3.7).

- [x] 2.2 On the emulator, the tunnel configured with a token and enabled: show the token in the connector's command line; the files that hold it and their modes (`grep -rl` under `/etc`, `/tmp`, `/var`); with `loglevel` debug, whether the system log or the log file holds it; and, with the token moved to the instance's environment by hand, that a changed token and `reload_config` replace the instance.

  Verify: the outcome recorded here; D3, D4 and the spec's secrecy scenarios follow what was seen, a file or log line that holds the token readable by others getting its own decision. Seen 2026-11-28 on the emulated R4S: the connector ran as `cloudflared tunnel --no-autoupdate --protocol auto --loglevel info --logfile /var/log/cloudflared.log run --token <token>`. The token was in `/etc/config/cloudflared`, 0600 and root's, and in no other file under `/etc`, `/tmp` or `/var`; with `loglevel` debug neither the system log nor the log file held it ("Settings: map[... token:*****]"). With the init script changed by hand to give the token as `TUNNEL_TOKEN` in the instance's environment, the command line ended at `run`, `/proc/<pid>/environ` (0400, root's) held the token, and another token with `reload_config` gave another process with the new one. cloudflared logs its `TUNNEL_` environment only for values without an equals sign, which a token's base64 padding is, so the tests look for the settings' line. D3's patch stays; no file or log line needs a decision.

- [x] 2.3 On the emulator, the connector running with the package's log file and the edge not answering: measure the file's growth over ten minutes, and show what LuCI's log page's source (`ubus call file read`) gives for a file beyond rpcd's limit.

  Verify: the outcome recorded here; if the file is bounded or read at any size, D5's patches go and design.md says so. Seen 2026-11-28 on the emulated R4S: with the edge not answering, the log file, 0644, held 37 kB ten minutes after the connector's start, three lines for each failed dial at the backoff's 32 s, and each start's connectivity checks, a table of some 9 kB; with the names not resolved (2.5) it held 53 kB after four minutes. `ubus call file read` gave a 200 kB file and refused a 300 kB one, "Operation not supported": rpcd reads no file of 256 KiB or more (`RPC_FILE_MAX_SIZE`). The premise holds, and D5's patches stay.

- [x] 2.4 On the emulator: show which transport and names the connector dials with (the stand-in's store under `protocol` `auto`), and what it does when the SRV lookup is refused (the fallback's wait).

  Verify: the outcome recorded here; D8's stand-in and the tests' timeouts follow it. Seen 2026-11-28 on the emulated R4S: the connector asked for the SRV records, the two names' addresses, and a TXT record of `cfd-features.argotunnel.com`, which the sandbox does not have ("Failed to fetch features, default to disable"); it ran its connectivity checks, then dialed both addresses with QUIC version 1 from the WAN's address, 18 datagrams within 45 s of its start, and after nine failed QUIC dials went on with TLS over TCP for `h2.cftunnel.com`, a dial each 32 s. It listens on 127.0.0.1:20241 for its metrics. The router's dnsmasq held the edge's addresses back at first, documentation ranges being private to its rebind protection ("possible DNS-rebind attack detected"): the suite's fixture for the emulated internet's domains now lets the edge's through too (D8). What a refused SRV lookup leads to is 2.5's.

- [x] 2.5 On the emulator, the tunnel enabled and the edge's names not resolved: show what the connector does and how often procd starts it again.

  Verify: the outcome recorded here; D6 follows it, or goes with its patch if the connector stays up or procd keeps starting it. Seen 2026-11-28 on the emulated R4S, the edge's addresses held back by the resolver: the connector logged its checks' failure, went on, and ended 30 s after its start with "Couldn't resolve SRV record ... no such host"; procd started it again after 5 s, five times, then logged "Instance cloudflared::cloudflared s in a crash loop 6 crashes, 27 seconds since last crash", three and a half minutes after the first start, and no connector ran from then on. The premise holds, and D6's patch stays.

## 3. The image (design D1 to D7, D10)

- [x] 3.1 Select `cloudflared` and `luci-app-cloudflared` in `config/services.seed`.

  Verify: the R4S builds; the image holds the two packages and LuCI's Simplified Chinese strings for the page, and "A fresh install" passes on its first boot. Seen 2026-11-28: the R4S builds (2.1) and, with the patches, again; "A fresh install" passes, and "The page and its log" finds the page's menu entries, its three views and its Simplified Chinese catalogue (`cloudflared.zh-cn.lmo`) on the image.

- [x] 3.2 Patch cloudflared's init script to give the token in the instance's environment (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`).

  Verify: "No process's arguments" and "A new token" pass; without the patch the token is on the command line (2.2). Seen 2026-11-28: `patches/packages/0025`, written up as "cloudflared: the tunnel token in the environment"; both tests pass on the image (4.1), the connector's command line ending at `run`.

- [x] 3.3 Patch cloudflared's configuration to name no log file (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Logged to the system log" passes; without the patch the file grows (2.3). Seen 2026-11-28: `patches/packages/0026`, "cloudflared: no log file by default"; the test passes on the image (4.1): the connector's lines are in the system log, the configuration names no file, `/var/log` holds none.

- [x] 3.4 Patch luci-app-cloudflared's log page to show the system log's lines of the connector, its ACL reading the log (`patches/luci/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "The page and its log" passes, and the page shows the connector's lines in a browser on the emulated router. Seen 2026-11-28: `patches/luci/0003`, "luci-app-cloudflared: the log page from the system log"; the test passes on the image (4.1), and in a browser on the emulated R4S the Log tab showed the connector's 66 lines of the system log under LuCI's filters.

- [x] 3.5 Patch cloudflared's init script to respawn the connector without a limit (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "Dialed after its names could not be resolved" passes; without the patch procd gives the connector up (2.5). Seen 2026-11-28: `patches/packages/0027`, "cloudflared: respawned without a limit"; the test passes on the image (4.1): with the edge's names held back the connector was started more than six times, and dialed the stand-in once they resolved again.

- [x] 3.6 Add the secret `cloudflare.tunnel_token` and `uci/cloudflared.uci.tmpl` (the tunnel, off) to `scripts/config-init.d`; describe the tunnel in `docs/services.md` (making it in the dashboard, its hostnames and Access, the token, what the router runs, checking it) and the secret and template in `docs/ops.md`.

  Verify: `just config-init` on a scratch directory writes both, and a push of that repository passes its checks; `just check` passes. Seen 2026-11-28: `just config-init` on a scratch directory wrote `uci/cloudflared.uci.tmpl` and, in the encrypted secrets, `cloudflare.tunnel_token`, empty; the push test's repository is config-init's with the token filled in and the tunnel on, and its push passes (1.3); `just check` passes.

- [x] 3.7 Review the UB-indicative warnings the new packages bring to the image: a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images. Seen 2026-11-28: both boards' builds report 49 UB-indicative warnings, as before the change: cloudflared is a Go program and the page is JavaScript, and neither brings a warning; the register stays as it is, and its tests pass on the emulated R4S and R6S (4.1).

- [x] 3.8 Patch luci-app-cloudflared's tunnels page to render a listing that failed (`patches/luci/`, `Upstream-Status: Pending`, `docs/patches.md`; design D10).

  Verify: in a browser on the emulated router, the connector running on a token, the page shows the pointer to the dashboard and the command's error, with no error dialog. Seen 2026-11-28: `patches/luci/0004`, "luci-app-cloudflared: the tunnels page says why it lists none". Before the patch the page showed LuCI's error dialog over "Loading view". With the patched view written onto the running emulated R4S, the connector on a token, it showed its heading, the pointer with its link, in Simplified Chinese, and cloudflared's "Error locating origin cert" below, with no dialog. The image built afterwards holds the patched view ("The page and its log" reads it there); the browser was not opened again on that image.

## 4. Verification

- [x] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module with the register's tests on the emulated R6S.

  Verify: every test of 1.2 and 1.3 passes, and the suites' other tests with them. Seen 2026-11-28: on the emulated R4S, the services and ops suites with the register's tests, the patch series' and the unit tests: 302 passed, 2 skipped (the two that only a UBSan build's traps make sense of), in 74 minutes, the Mac's load mean 5.2, at most 16.7, over 75 samples. On the emulated R6S, the new module and the register's tests: 16 passed, 2 skipped, the load mean 2.9, at most 4.4.

- [x] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change. Seen: the stack's run on main at 811edcf (build 46311665624, 2026-11-30) failed the R4S's `services` job alone, in dynamic DNS's test of a redial, of a cause in ddns-scripts (dynamic-dns-ifup); main's run at 38456a2 with that change (build 46363563789, check 46363563812, 2026-11-30) is the release verification: every job passed on both boards, the upgrade drill included (`docs/ci.md`).

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
