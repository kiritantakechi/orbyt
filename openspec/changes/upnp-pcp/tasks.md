# Tasks

## 1. The tests (design D8)

- [ ] 1.1 Add the three clients to the sandbox's probe: `igd`, `natpmp` and `pcp`, with unit tests in `tests/unit/` against local stand-ins.

  Verify: the unit tests pass; `just check` passes.

- [ ] 1.2 Add `tests/network/test_port_mapping.py` with the scenarios of `network/port-mapping` and the new scenario of `network/nat`.

  Verify: spec-coverage reports every scenario covered; the tests pass on the image of 3.x.

## 2. The premises (design D1 to D7)

- [x] 2.1 Build the R4S with the two packages selected and no patch: record what they add to the image and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.5 follow it. Seen 2026-11-29: the R4S builds with the two packages; `miniupnpd` is 226 kB in the root filesystem, the sysupgrade archive grows from 70.57 to 70.66 MB and the factory image from 143.80 to 143.99 MB; the image holds LuCI's Simplified Chinese catalogue for the page. The build's report stays at 49 warnings, none in the new packages (3.5). On the fresh image the configuration is off, no daemon runs, and the package's three chains are in fw4's table, empty.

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

## 3. The image (design D1 to D7)

- [ ] 3.1 Select `miniupnpd-nftables` and `luci-app-upnp` in `config/services.seed`.

  Verify: the R4S builds; the image holds the two packages and LuCI's Simplified Chinese strings for the page, and "A fresh install" passes.

- [ ] 3.2 Add the port-mapping defaults to `files/etc/uci-defaults` (the permission rules around einat's range, behind their marker) and the marker to `files/lib/upgrade/keep.d`.

  Verify: "A port of the NAT's range" passes; on a fresh image the rules are the defaults'.

- [ ] 3.3 Patch miniupnpd's package: a respawn in its init script, and for its nftables build a script fw4 runs after each reload, which restarts a running daemon, registered at first boot (`patches/packages/`, `Upstream-Status: Pending`, each written up in `docs/patches.md`).

  Verify: "After a firewall reload", "After a redial" and "The daemon killed" pass; without each patch its premise's fault shows.

- [ ] 3.4 Describe port mapping in `docs/services.md`: turning it on, what a host may ask for and why einat's range is not among it, how it sits beside the full-cone NAT, and what 2.6 showed for IPv6.

  Verify: `just check` passes.

- [ ] 3.5 Review the UB-indicative warnings the new packages bring to the image: a patch for what is undefined behavior, an entry of the register with its reason for the rest (`tests/reviewed-warnings.toml`).

  Verify: the quality suite's register tests pass on both boards' images.

## 4. Verification

- [ ] 4.1 Run the network and services suites on the emulated R4S with the image of 3.x, the Mac's load gated and sampled, and the new module with the register's tests on the emulated R6S.

  Verify: every test of 1.2 passes, and the suites' other tests with them.

- [ ] 4.2 CI's release verification: the one run on the stack's final head builds and tests both boards with this change (2026-11-19: CI runs only to verify a release; changes are verified locally until then).

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change.

## Workflow follow-up

- The stack (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp) is verified locally change by change, each on a branch from the one before; on its final head the changes are archived in that order, main fast-forwards to it and is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
- This change was proposed from lan-services' head while that change waited for a decision on its accounting; it is rebased onto lan-services' final head before its own verification.
