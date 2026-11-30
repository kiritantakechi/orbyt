# Tasks

## 1. The tests (design D9)

- [x] 1.1 Add the three clients to the sandbox's probe: `igd`, `natpmp` and `pcp`, with unit tests in `tests/unit/` against local stand-ins.

  Verify: the unit tests pass; `just check` passes. Seen 2026-11-29: `orbyt_tests.sandbox.portmap`, a module beside the probe: NAT-PMP's external address and mapping, PCP's mapping over either family, and UPnP IGD by an SSDP search, the gateway's description and its WAN connection service's SOAP actions. The stand-ins are the protocols' own bytes: `unit/test_portmap.py`'s seven tests hold each request and answer against messages written out from RFC 6886, RFC 6887 and an IGD's description; the exchanges themselves ran against miniupnpd on the emulator (2.2). `just check` passes.

- [x] 1.2 Add `tests/network/test_port_mapping.py` with the scenarios of `network/port-mapping` and the new scenario of `network/nat`.

  Verify: spec-coverage reports every scenario covered; the tests pass on the image of 3.x. Seen 2026-11-29: the module's thirteen tests and the NAT module's eleven, the new scenario's among them (it lives there: a module tests one capability), pass on the emulated R4S with 3.x's image; spec-coverage counts every scenario of the two capabilities covered. The first run failed the page's test, which found that LuCI's backend lists no mapping (3.4).

## 2. The premises (design D1 to D7)

- [x] 2.1 Build the R4S with the two packages selected and no patch: record what they add to the image and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.6 follow it. Seen 2026-11-29: the R4S builds with the two packages; `miniupnpd` is 226 kB in the root filesystem, the sysupgrade archive grows from 70.57 to 70.66 MB and the factory image from 143.80 to 143.99 MB; the image holds LuCI's Simplified Chinese catalogue for the page. The build's report stays at 49 warnings, none in the new packages (3.6). On the fresh image the configuration is off, no daemon runs, and the package's three chains are in fw4's table, empty.

- [x] 2.2 On the emulator, port mapping enabled: show what the daemon answers on the emulated WAN with and without `ext_allow_private_ipv4`; that a UPnP mapping and a NAT-PMP mapping to a LAN host's port outside einat's range carry a TCP connection and a UDP exchange from the internet, with the addresses and ports each side sees and the flow's state; and what a mapping inside einat's range does.

  Verify: the outcome recorded here; D2 and D6 follow it. A mapping outside the range that does not carry is brought back before a fix is chosen. Seen 2026-11-29 on the emulated R4S, honk running. Enabled as the package has it, the daemon logs "Reserved / private IP address 192.0.2.82 on ext interface pppoe-wan: Port forwarding is impossible": the IGD reports an empty external address and refuses a mapping (error 501), NAT-PMP answers result 3 and PCP result 8. With `ext_allow_private_ipv4` all three give the WAN's address and a mapping: by IGD TCP 40000, by NAT-PMP UDP 40001, by PCP TCP 40002, each to the client's port 8007, a `dnat` and an accept rule for each in fw4's table. From the emulated internet a TCP connection to each mapped port reached the client's server, which saw the internet host's own address; the UDP exchange's answer came from the WAN's address; the connection table held each flow translated to the client and offloaded; an unmapped port was refused. Inside einat's range the daemon gave the mappings as readily (TCP 25000, UDP 25001) and nothing sent to them arrived: no answer to the SYN, none to the datagram. D2 and D6 stay.

- [x] 2.3 On the emulator: a request to map to another host's address, and the daemon's ports from the internet's side.

  Verify: the outcome recorded here; D3 follows it. Seen 2026-11-29: a request by UPnP to map to the other LAN client's address is refused (error 606, "Action not authorized"), as is one for public port 443 and one for an internal port below 1024. The daemon listens for HTTP on every address (`:::5000`), for SSDP on every address and for NAT-PMP and PCP on the LAN's and on IPv6's; from the internet's side port 5000 is refused and a NAT-PMP request gets no answer. D3 stays.

- [x] 2.4 On the emulator, a mapping in force: show the daemon's chains and a connection to the mapped port after `fw4 reload`, after a redial, and after a restart of the daemon.

  Verify: the outcome recorded here; D4 follows it, with the means chosen for what was seen. Seen 2026-11-29: five mappings in force; after `fw4 reload` the daemon's chains held no rule, the daemon was the same process with its five leases, and the mapped TCP ports were refused and the UDP one unanswered. After a redial (`ifup wan`, the address going from 192.0.2.82 to 192.0.2.83) the same: fw4's hotplug script reloaded the firewall three times, and the chains were empty with the daemon running on. A restart of the daemon wrote the five rules again from its lease file ("Reloading rules from lease file"), and the ports carried again. The premise holds. The means: fw4 runs a configured script after each reload, and the script restarts a running daemon (D4).

- [x] 2.5 On the emulator: kill the daemon, and show whether procd starts it again and what becomes of its mappings.

  Verify: the outcome recorded here; D5's patch stays only if the daemon stays down. Seen 2026-11-29: `kill -9`; ten seconds later procd's service list showed the instance not running, exit code 137, and it stayed so until its init script was started by hand. Its rules stayed in fw4's table meanwhile, so the mappings went on carrying, with nobody to expire them. The premise holds, and D5's patch stays.

- [x] 2.6 On the emulator: a LAN host's PCP request for a port of its own global IPv6 address, and a connection to it from the internet before and after.

  Verify: the outcome recorded here; D7 follows it: a requirement and a test, or a Non-Goal. Seen 2026-11-29: a TCP connection from the emulated internet to the client's global IPv6 address and port 8007 was refused; the client's PCP request over IPv6 to the router's LAN address, for that port of its own address, was answered with result 0 and that address; the connection was then accepted, an accept rule for the address and port in `upnp_forward` and the lease in the IPv6 lease file, both there again after a restart of the daemon. The premise holds: the capability gets its requirement and test (D7).

## 3. The image (design D1 to D8)

- [x] 3.1 Select `miniupnpd-nftables` and `luci-app-upnp` in `config/services.seed`.

  Verify: the R4S builds; the image holds the two packages and LuCI's Simplified Chinese strings for the page, and "A fresh install" passes. Seen 2026-11-29: the R4S builds (2.1) and, with the patches, again; the image holds the two packages and `upnp.zh-cn.lmo`; "A fresh install" passes: port mapping off, no daemon, no IGD found and no NAT-PMP answer.

- [x] 3.2 Add the port-mapping defaults to `files/etc/uci-defaults` (the permission rules around einat's range, behind their marker) and the marker to `files/lib/upgrade/keep.d`.

  Verify: "A port of the NAT's range" passes; on a fresh image the rules are the defaults'. Seen 2026-11-29: `96-orbyt-port-mapping` and its marker's keep.d entry; on the fresh image the rules allow public ports 1024-19999 and 30000-65535 and deny the rest, and a request for port 25000, of einat's range, is refused (error 606) while einat translates as before. The test passes.

- [x] 3.3 Patch miniupnpd's package: a respawn in its init script, and for its nftables build a script fw4 runs after each reload, which restarts a running daemon, registered at first boot (`patches/packages/`, `Upstream-Status: Pending`, each written up in `docs/patches.md`).

  Verify: "After a firewall reload", "After a redial" and "The daemon killed" pass; without each patch its premise's fault shows. Seen 2026-11-29: `patches/packages/0033`, written up as "miniupnpd: the daemon respawned", and `0034`, "miniupnpd: the mappings written again after a firewall reload"; the three tests pass on the image: a mapped port carries again after `fw4 reload` and at the WAN's new address after a redial, and a killed daemon is back with its mapping.

- [x] 3.4 Patch luci-app-upnp's backend to read a mapping's rule with its counter (`patches/luci/`, `Upstream-Status: Pending`, `docs/patches.md`; design D8).

  Verify: "The page and its mappings" passes; without the patch the backend lists no mapping. Seen 2026-11-29: `patches/luci/0006`, "luci-app-upnp: mappings listed whose rules count packets"; on the image before it the test failed, `get_status` listing no rule for a mapping in force; with it the test passes.

- [x] 3.5 Describe port mapping in `docs/services.md`: turning it on, what a host may ask for and why einat's range is not among it, how it sits beside the full-cone NAT, and what 2.6 showed for IPv6.

  Verify: `just check` passes. Seen 2026-11-29: `docs/services.md`, "Port mapping"; `just check` passes.

- [x] 3.6 Review the UB-indicative warnings the new packages bring to the image: a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images. Seen 2026-11-30: both boards' builds report the 49 warnings they reported before the change, in the same twelve packages, none in miniupnpd: there is nothing to patch and nothing to add to the register. `quality/test_undefined_behavior.py` passes on both images (five tests; the two of a trap are skipped on an image built without the sanitizer).

## 4. Verification

- [x] 4.1 Run the network and services suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module with the register's tests on the emulated R6S.

  Verify: every test of 1.2 passes, and the suites' other tests with them.

  Seen 2026-11-29, on the emulated R4S with the image of e4930ea, the whole suite (the Mac's load mean 4.2, max 19.1 over 291 samples): 711 passed, 4 skipped and 2 errors in 4:50:09, the network and services suites without a failure. The two errors were the upstream-bump drill's: its fixture's secrets lacked `cloudflare`, which the skeleton's templates have named since dynamic-dns ("no secret cloudflare.api_token"), a defect of the fixture and none of this change; db89acc gives the fixture what the skeleton holds, and both of the drill's tests pass on the R4S image of the stack's head (243 passed and 2 skipped with the network and services suites, honk-closed-spares 3.1). Seen 2026-11-30, on the emulated R6S with the image of the stack's head, the whole suite (load mean 6.1, max 15.9 over 281 samples): 715 passed and 3 skipped in 4:40:34, `network/test_port_mapping.py` and the register's tests among them.

- [x] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change. Seen: the stack's run on main at 811edcf (build 46311665624, 2026-11-30) failed the R4S's `services` job alone, in dynamic DNS's test of a redial, of a cause in ddns-scripts (dynamic-dns-ifup); main's run at 38456a2 with that change (build 46363563789, check 46363563812, 2026-11-30) is the release verification: every job passed on both boards, the upgrade drill included (`docs/ci.md`).

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
- This change was proposed from lan-services' head while that change waited for a decision on its accounting; it was rebased onto lan-services' final head (62613b4) before its own verification.
- 2026-11-29: the stack has a sixth change, honk-closed-spares, by the maintainer's decision; its head is the stack's final head, and what the list above says of the final head holds of it.
