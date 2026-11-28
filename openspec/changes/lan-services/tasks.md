# Tasks

## 1. The tests (design D10)

- [x] 1.1 Add a WebSocket client to the sandbox's probes (the handshake, masked frames, text and binary messages, from the standard library), with unit tests in `tests/unit/` against a local server.

  Verify: the unit tests pass; `just check` passes. Seen 2026-11-29: the probe's `terminal` holds a ttyd session over its WebSocket: the handshake, the opening message with the page's token, masked frames, pings answered, output read across fragments, each line typed once the text before it showed. `unit/test_terminal_probe.py`'s three tests pass against a stand-in on a socket pair (a session reached, one the server closes, a refused upgrade), with the probe's other 21; `just check` passes.

- [ ] 1.2 Add `tests/services/test_traffic_accounting.py` with the scenarios of `services/traffic-accounting`.

  Verify: spec-coverage reports every scenario of the capability covered; the tests pass on the image of 3.x.

- [x] 1.3 Add `tests/services/test_web_terminal.py` with the scenarios of `services/web-terminal`.

  Verify: spec-coverage reports every scenario of the capability covered; the tests pass on the image of 3.x. Seen 2026-11-29: the module's eleven tests pass on the emulated R4S with 3.x's image, at the first run; spec-coverage counts the capability's eleven scenarios covered (the eight still missing are the accounting's). The two scenarios of the page's choice are covered by the view's source and the catalogue on the image; what the page shows is 3.6's browser check.

## 2. The premises (design D1 to D8)

- [x] 2.1 Build the R4S with the four packages selected and no patch: record what they add to the image and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.9 follow it. Seen 2026-11-29: the R4S builds with the four packages. `ttyd` is 644 kB, libwebsockets 677 kB, libuv 230 kB, libcap 44 kB and `nlbwmon` 36 kB in the root filesystem; the sysupgrade archive grows from 69.8 to 70.6 MB and the factory image from 142.2 to 143.8 MB; the image holds LuCI's Simplified Chinese catalogues for both pages. The build's report stays at 49 warnings, none of them in the new packages or ttyd's libraries (3.9).

- [x] 2.2 On the emulator, with the package's configuration: a LAN client downloads a file of known size from the emulated internet over IPv4, over IPv6, and through a connection the transparent proxy takes; show the flows offloaded, what `nlbw` counts for the client after each, and which entries the router's own traffic and the proxy's connections make.

  Verify: the outcome recorded here; D2 follows what was seen. A path whose bytes are missing or counted twice is brought back before a fix is chosen. Seen 2026-11-29 on the emulated R4S, a LAN client's iperf3 transfers of a set size: an 8 MiB download over IPv4 was counted as 8 555 274 bytes received (the payload and 2 % of headers), one over IPv6 as 8 513 805, and a 4 MiB upload as 4 233 892 bytes sent, each once the daemon had refreshed its counters, with the flowtable's `counter` in fw4's ruleset and offloaded flows in the connection table. An 8 MiB download through a connection the proxy took was counted nowhere: the client's entry did not grow and no other did. honk's LAN programs redirect a connection they take to `dae0`, into honk's own namespace (`daens`), before netfilter sees a packet of it; the main namespace's connection table holds only honk's own connection to its node, from the WAN's address, and `daens` tracks no connections at all. With the stock ranges a WAN address in a private range would get that connection's bytes as a device of its own. The router's own LAN address has an entry too, for its DNS over IPv6 from that address. The premise falls for the proxy's path: it is brought back (design D2), and nothing of 3.x for the accounting is done before the decision.

- [x] 2.3 On the emulator: show whether the daemon writes its database when procd stops it and what a restart of the router keeps, the size of a period's file, and whether the upgrade's list (`sysupgrade -l`) holds a kept directory's files.

  Verify: the outcome recorded here; D3 follows it. Seen 2026-11-29 on the emulated R4S: a restart of the service wrote the database (the period's file, `20261101.db.gz`, went from 36 to 138 bytes with three hosts' entries) and the counts read afterwards were those before it; `sysupgrade -l` listed the file once a keep.d entry named its directory. A killed daemon (2.5) writes nothing: what a power cut loses is what was counted since the last commit. The premise holds.

- [x] 2.4 On the emulator: after a redial that brings another IPv6 prefix, show the daemon's `-s` arguments and whether a download over IPv6 is counted.

  Verify: the outcome recorded here; subnets that stay the old prefix's get their own decision in design.md. Seen 2026-11-29 on the emulated R4S, the LAN's ULA prefix changed in place of the delegated one (the emulated ISP delegates the same prefix at every dial): fifteen seconds after the reload the daemon was another process with the new prefix among its `-s` arguments and the old one gone. The init script's interface triggers restart it; no decision is needed.

- [x] 2.5 On the emulator: kill nlbwmon and ttyd, and show whether procd starts either again.

  Verify: the outcome recorded here; D4's patches stay only for a daemon that stays down. Seen 2026-11-29 on the emulated R4S: `kill -9` of both; ten seconds later neither ran, procd's service list showing each instance not running with exit code 137, and neither came back until its init script was started by hand. The premise holds for both, and D4's patches stay.

- [x] 2.6 On the emulator, a fresh image: show the terminal's instance after the boot, the addresses it listens on, what the WAN's side gets at its port, what a session reaches with no root password and with one, and the instance after the LAN's interface was restarted.

  Verify: the outcome recorded here; D5 follows it, an instance that is gone getting its own decision. Seen 2026-11-29 on the emulated R4S, a fresh image: ttyd runs after the boot as `ttyd -i br-lan -W /bin/login` and listens on 10.0.0.1:7681 alone (IPv4; libwebsockets reports IPv6 off). From the internet's side the WAN address refuses port 7681, as it does 22 and 80. A LAN client gets the terminal's page, and a WebSocket session reaches `orbyt login:`; with no root password, `root` alone gives root's shell (`id -u` prints 0); with a password set, another password gets "Login incorrect" and the right one the shell. ttyd pings a session every five seconds and closes one that does not answer. After the LAN's interface was taken down and up, the same process was still listed as listening on 10.0.0.1:7681 and refused every connection, from the LAN and on the router itself, while ports 22 and 80 answered: netifd had made the bridge anew (its index went from 5 to 27), and ttyd's socket stays bound to the device that is gone. A restart of ttyd brought the terminal back. The instance that is there but deaf gets its own decision (design D6).

- [x] 2.7 In a browser on the emulated router: the stock terminal page in a web interface opened over HTTP and over HTTPS, and a frame over TLS on another port with the web server's certificate.

  Verify: the outcome recorded here; D7's second instance and patch stay only if the stock page shows no terminal under HTTPS. Seen 2026-11-29, in the browser pane against the emulated R4S through a forward on the Mac's loopback: over HTTP the stock page shows the terminal, a frame at `http://<host>:7681/` with the login prompt. The HTTPS half could not be seen there: the pane does not open a page whose certificate the Mac does not trust (continuing is the user's choice alone), and a loopback address is exempt from the rule in question besides. That rule is the web platform's: a page loaded over HTTPS may not load a frame over plain HTTP (Mixed Content, blockable content), in every current browser, so the stock page's frame at `http://<host>:7681/` is blocked there. Found on the way: the pair uhttpd signs itself is a DER certificate, which ttyd's TLS (libwebsockets on OpenSSL) does not read ("PEM routines::no start line", the instance ends at once); with a PEM pair an instance on port 7682 served the same certificate as port 443, and plain HTTP to that port was redirected to HTTPS. A TLS instance with the web server's own pair on a fresh image is therefore out, and D7 changes: TLS for the terminal where there is a certificate to give it, and the page saying what it cannot show.

- [x] 2.8 On the emulator: a TLS instance with the web server's pair; replace the pair, send the ACME event, and show which certificate the instance serves.

  Verify: the outcome recorded here; D8's patch stays only if the old certificate is still served. Seen 2026-11-29 on the emulated R4S, uhttpd and a TLS instance of ttyd on one PEM pair: after the pair's files were replaced and `acme.renew` sent, port 443 served the new certificate and port 7682 the old one, ttyd's processes unchanged. The premise holds, and D8's patch stays.

## 3. The image (design D1 to D9)

- [x] 3.1 Select `nlbwmon`, `luci-app-nlbwmon`, `ttyd` and `luci-app-ttyd` in `config/services.seed`.

  Verify: the R4S builds; the image holds the four packages and LuCI's Simplified Chinese strings for their pages. Seen 2026-11-29: the R4S builds (2.1), and again with the patches; the image holds the four packages and both catalogues (`nlbwmon.zh-cn.lmo`, `ttyd.zh-cn.lmo`). Whether nlbwmon stays selected waits for the decision on the proxy's path.

- [ ] 3.2 Add `files/etc/uci-defaults/95-orbyt-lan-services` (the counted network, the database's directory and commit interval, behind its marker) and `files/lib/upgrade/keep.d/orbyt-lan-services` (the marker, the database's directory). Waits for the decision on the proxy's path (design D2).

  Verify: on a fresh image the configuration is the defaults'; "On the upgrade's list" passes.

- [ ] 3.3 Patch nlbwmon's init script to respawn the daemon (`patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`). Waits for the decision on the proxy's path (design D2).

  Verify: "The daemon killed" passes; without the patch the daemon stays down (2.5).

- [x] 3.4 Patch ttyd's init script to respawn the server (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "The server killed" passes; without the patch the server stays down (2.5). Seen 2026-11-29: `patches/packages/0028`, written up as "ttyd: the server respawned"; the test passes on the image (4.1).

- [x] 3.5 Patch ttyd's init script to restart an instance whose certificate changed (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`).

  Verify: "A new certificate" passes; without the patch the old certificate is served (2.8). Seen 2026-11-29: `patches/packages/0030`, "ttyd: restarted on a changed certificate"; the test passes on the image (4.1): the TLS instance serves the new pair after `acme.renew`, the plain instance untouched.

- [x] 3.6 Patch luci-app-ttyd's terminal page to show the instance of the page's scheme, and to say what a page opened over HTTPS cannot show, with a link to it (`patches/luci/`, `Upstream-Status: Pending`, `docs/patches.md`; design D7).

  Verify: "The page follows its scheme" and "No terminal over the page's scheme" pass; in a browser on the emulated router the page shows the terminal in a web interface opened over HTTP, and the page's choice for a page opened over HTTPS is seen there as far as the browser at hand allows (2.7). Seen 2026-11-29: `patches/luci/0005`, "luci-app-ttyd: the terminal page follows its scheme"; both tests pass on the image. In the browser against the emulated R4S over HTTP the page shows the terminal in its frame; the image's view, asked there for a page opened over HTTPS, chooses the TLS instance where there is one and the notice where there is none, and the notice's markup put in the page shows both strings in Simplified Chinese with the link. A page actually opened over HTTPS was not seen: the browser at hand opens none with the router's certificate (2.7).

- [x] 3.7 Patch ttyd's init script to name an `@interface` instance's device as the instance's and reload when the interface comes up, and to start no such instance while its interface has no device (`patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`; design D6).

  Verify: "After the LAN was set up anew" passes; without the patch the instance refuses every connection after the LAN's restart (2.6). Seen 2026-11-29: `patches/packages/0029`, "ttyd: an instance follows its interface's device"; the test passes on the image (4.1): after the LAN's down and up the server is another process on the LAN's address and a LAN client holds a session.

- [ ] 3.8 Describe the two services in `docs/services.md`: what is counted, where the counts are kept and how to count another network; the terminal, its login, and the template lines that give it a TLS instance with the ACME certificate.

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
