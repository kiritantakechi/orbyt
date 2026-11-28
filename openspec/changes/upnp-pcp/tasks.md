# Tasks

## 1. The tests (design D8)

- [ ] 1.1 Add the three clients to the sandbox's probe: `igd`, `natpmp` and `pcp`, with unit tests in `tests/unit/` against local stand-ins.

  Verify: the unit tests pass; `just check` passes.

- [ ] 1.2 Add `tests/network/test_port_mapping.py` with the scenarios of `network/port-mapping` and the new scenario of `network/nat`.

  Verify: spec-coverage reports every scenario covered; the tests pass on the image of 3.x.

## 2. The premises (design D1 to D7)

- [ ] 2.1 Build the R4S with the two packages selected and no patch: record what they add to the image and what the build's warnings report brings.

  Verify: the outcome recorded here; D1 and task 3.5 follow it.

- [ ] 2.2 On the emulator, port mapping enabled: show what the daemon answers on the emulated WAN with and without `ext_allow_private_ipv4`; that a UPnP mapping and a NAT-PMP mapping to a LAN host's port outside einat's range carry a TCP connection and a UDP exchange from the internet, with the addresses and ports each side sees and the flow's state; and what a mapping inside einat's range does.

  Verify: the outcome recorded here; D2 and D6 follow it. A mapping outside the range that does not carry is brought back before a fix is chosen.

- [ ] 2.3 On the emulator: a request to map to another host's address, and the daemon's ports from the internet's side.

  Verify: the outcome recorded here; D3 follows it.

- [ ] 2.4 On the emulator, a mapping in force: show the daemon's chains and a connection to the mapped port after `fw4 reload`, after a redial, and after a restart of the daemon.

  Verify: the outcome recorded here; D4 follows it, with the means chosen for what was seen.

- [ ] 2.5 On the emulator: kill the daemon, and show whether procd starts it again and what becomes of its mappings.

  Verify: the outcome recorded here; D5's patch stays only if the daemon stays down.

- [ ] 2.6 On the emulator: a LAN host's PCP request for a port of its own global IPv6 address, and a connection to it from the internet before and after.

  Verify: the outcome recorded here; D7 follows it: a requirement and a test, or a Non-Goal.

## 3. The image (design D1 to D7)

- [ ] 3.1 Select `miniupnpd-nftables` and `luci-app-upnp` in `config/services.seed`.

  Verify: the R4S builds; the image holds the two packages and LuCI's Simplified Chinese strings for the page, and "A fresh install" passes.

- [ ] 3.2 Add the port-mapping defaults to `files/etc/uci-defaults` (the permission rules around einat's range, behind their marker) and the marker to `files/lib/upgrade/keep.d`, if 2.2 holds.

  Verify: "A port of the NAT's range" passes; on a fresh image the rules are the defaults'.

- [ ] 3.3 What 2.4 and 2.5 call for in miniupnpd's package: its mappings written again after a firewall reload, a respawn (`patches/packages/`, `Upstream-Status: Pending`, each written up in `docs/patches.md`).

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
