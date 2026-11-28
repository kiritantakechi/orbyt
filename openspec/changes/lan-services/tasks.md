# Tasks

## 1. The tests (design D9)

- [ ] 1.1 Add a WebSocket client to the sandbox's probes (the handshake, masked frames, text and binary messages, from the standard library), with unit tests in `tests/unit/` against a local server.

  Verify: the unit tests pass; `just check` passes.

- [ ] 1.2 Add `tests/services/test_traffic_accounting.py` with the scenarios of `services/traffic-accounting`.

  Verify: spec-coverage reports every scenario of the capability covered; the tests pass on the image of 3.x.

- [ ] 1.3 Add `tests/services/test_web_terminal.py` with the scenarios of `services/web-terminal`.

  Verify: spec-coverage reports every scenario of the capability covered; the tests pass on the image of 3.x.

## 2. The premises (design D1 to D7)

- [ ] 2.1 Build the R4S with the four packages selected and no patch: record what they add to the image and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.9 follow it.

- [ ] 2.2 On the emulator, with the package's configuration: a LAN client downloads a file of known size from the emulated internet over IPv4, over IPv6, and through a connection the transparent proxy takes; show the flows offloaded, what `nlbw` counts for the client after each, and which entries the router's own traffic and the proxy's connections make.

  Verify: the outcome recorded here; D2 follows what was seen. A path whose bytes are missing or counted twice is brought back before a fix is chosen.

- [ ] 2.3 On the emulator: show whether the daemon writes its database when procd stops it and what a restart of the router keeps, the size of a period's file, and whether the upgrade's list (`sysupgrade -l`) holds a kept directory's files.

  Verify: the outcome recorded here; D3 follows it.

- [ ] 2.4 On the emulator: after a redial that brings another IPv6 prefix, show the daemon's `-s` arguments and whether a download over IPv6 is counted.

  Verify: the outcome recorded here; subnets that stay the old prefix's get their own decision in design.md.

- [ ] 2.5 On the emulator: kill nlbwmon and ttyd, and show whether procd starts either again.

  Verify: the outcome recorded here; D4's patches stay only for a daemon that stays down.

- [ ] 2.6 On the emulator, a fresh image: show the terminal's instance after the boot, the addresses it listens on, what the WAN's side gets at its port, what a session reaches with no root password and with one, and the instance after the LAN's interface was restarted.

  Verify: the outcome recorded here; D5 follows it, an instance that is gone getting its own decision.

- [ ] 2.7 In a browser on the emulated router: the stock terminal page in a web interface opened over HTTP and over HTTPS, and a frame over TLS on another port with the web server's certificate.

  Verify: the outcome recorded here; D6's second instance and patch stay only if the stock page shows no terminal under HTTPS.

- [ ] 2.8 On the emulator: a TLS instance with the web server's pair; replace the pair, send the ACME event, and show which certificate the instance serves.

  Verify: the outcome recorded here; D7's patch stays only if the old certificate is still served.

## 3. The image (design D1 to D8)

- [ ] 3.1 Select `nlbwmon`, `luci-app-nlbwmon`, `ttyd` and `luci-app-ttyd` in `config/services.seed`.

  Verify: the R4S builds; the image holds the four packages and LuCI's Simplified Chinese strings for their pages.

- [ ] 3.2 Add `files/etc/uci-defaults/95-orbyt-lan-services` (the counted network, the database's directory and commit interval, the terminal's TLS instance, behind its marker) and `files/lib/upgrade/keep.d/orbyt-lan-services` (the marker, the database's directory).

  Verify: on a fresh image the configuration is the defaults'; "On the upgrade's list" and "Over TLS with the web server's certificate" pass.

- [ ] 3.3 Patch nlbwmon's init script to respawn the daemon (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`), if 2.5 holds.

  Verify: "The daemon killed" passes; without the patch the daemon stays down (2.5).

- [ ] 3.4 Patch ttyd's init script to respawn the server (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`), if 2.5 holds.

  Verify: "The server killed" passes; without the patch the server stays down (2.5).

- [ ] 3.5 Patch ttyd's init script to restart an instance whose certificate changed (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`), if 2.8 holds.

  Verify: "A new certificate" passes; without the patch the old certificate is served (2.8).

- [ ] 3.6 Patch luci-app-ttyd's terminal page to show the instance of the page's scheme (`patches/luci/`, `Upstream-Status: Pending`, `docs/patches.md`), if 2.7 holds.

  Verify: "The page follows its scheme" passes, and in a browser on the emulated router the page shows a terminal in a web interface opened over HTTP and in one opened over HTTPS.

- [ ] 3.7 What 2.2, 2.4 and 2.6 bring: a fix at its cause for each path that is not counted right and for an instance that is not there, each with its decision in design.md.

  Verify: the scenarios of "Each LAN device's traffic counted" and "A terminal on the LAN alone" pass.

- [ ] 3.8 Describe the two services in `docs/services.md`: what is counted, where the counts are kept and how to count another network; the terminal, its login and its two schemes, and the template lines that give it the ACME certificate.

  Verify: `just check` passes.

- [ ] 3.9 Review the UB-indicative warnings the new packages bring to the image: a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images.

## 4. Verification

- [ ] 4.1 Run the services and ops suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the two new modules with the register's tests on the emulated R6S.

  Verify: every test of 1.2 and 1.3 passes, and the suites' other tests with them.

- [ ] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change.

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
