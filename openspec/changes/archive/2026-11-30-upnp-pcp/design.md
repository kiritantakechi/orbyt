# Design

## Context

- miniupnpd 2.3.11 is in the packages feed, built twice; `miniupnpd-nftables` is the one for fw4. It answers UPnP IGD (SSDP on UDP 1900, its description and SOAP over HTTP on port 5000), NAT-PMP and PCP (UDP 5351), on the devices of its `internal_iface` (`lan`). It is built with IGDv2, IPv6, a lease file, and a check of ports in use.
- Its configuration, `/etc/config/upnpd`, is off (`enabled 0`), with UPnP and NAT-PMP both on once it is, `secure_mode` on (a host maps to its own address alone), a lease file in memory (`/var/run/miniupnpd.leases`), and two permission rules: public and internal ports from 1024 up allowed, everything else denied. The external interface is found through ubus, the WAN's device (`pppoe-wan`).
- A mapping is nftables rules in fw4's own table: the package adds three empty chains to it (`upnp_prerouting`, `upnp_forward`, `upnp_postrouting`) through `/usr/share/nftables.d`, jumped to from fw4's `dstnat`, `forward` and `srcnat`; miniupnpd writes a `dnat` rule and an accept for each mapping. fw4 makes its whole table anew at every reload, the package's chains empty among it.
- The init script writes `/var/etc/miniupnpd.conf` and starts one procd instance with no respawn; it reloads on a change of its own configuration, and the instance names the firewall's configuration as one of its files. A hotplug script restarts the daemon when the WAN's device comes up under another name than the configuration it wrote holds.
- miniupnpd takes an external address in a reserved range for a sign that the router is itself behind a NAT, and gives no mapping then, unless `ext_allow_private_ipv4` is set or STUN says otherwise. The emulated ISP's addresses are of the documentation ranges, which are reserved.
- The image's NAT44 is einat's, at the tc hooks of `pppoe-wan`, before netfilter on the way in and after it on the way out. It translates TCP and UDP into its range of public ports, 20000 to 29999 (`einat.config.ports`); traffic on the WAN's own address with a port outside that range it passes through untouched, to the kernel. fw4 accepts from the WAN what einat marked as translated back (network/nat), and masquerades what einat does not translate.
- A firewall reload happens at every dial (fw4's own hotplug script) and whenever a service that brings firewall rules through procd starts or stops.
- luci-app-upnp has a page under Services with the configuration and the mappings in force, which its rpcd backend reads from the lease file and from `nft list chain inet fw4 upnp_prerouting`, and can delete.
- The emulated internet and the LAN clients run the sandbox's probe (`orbyt_tests.sandbox.netprobe`): a server that reports who reached it, and clients for TCP, UDP and more.
- CI runs once, on the final head of a stack, as its release verification; a change is verified locally until then (2026-11-19).

## Goals / Non-Goals

**Goals:**
- A LAN host that asks for a port gets one that works, by any of the three protocols, beside the full-cone NAT and without touching it.
- No port opened that nobody on the LAN asked for, and none asked for from outside it.
- A mapping that lasts as long as its lease, whatever the firewall and the WAN do meanwhile.

**Non-Goals:**
- Port mapping on by default: it lets every LAN host open ports to itself, and the administrator decides that.
- Mappings kept through a restart of the router: hosts renew them, as the protocols expect.
- A router that is itself behind another NAT (STUN, a private WAN address): the mappings would open nothing upstream.
- IPv6 pinholes by UPnP IGD's own firewall service (WANIPv6FirewallControl): the tests ask by PCP, which the daemon answers for both families.
- Port forwards the administrator configures (fw4's redirects), which are not this daemon's.

## Decisions

### D1: The feed's packages, off

`miniupnpd-nftables` and `luci-app-upnp` are selected in `config/services.seed`. The package's `enabled 0` stays: a fresh install and an upgrade that brings the package answer no request. Task 2.1 records what they add to the image and to the build's warnings report.

### D2: A host asks for ports around einat's range

The image's permission rules allow public ports from 1024 up to einat's range and from its end up, and deny the rest, einat's range among it: inside the range a packet from the internet meets einat first, which knows nothing of miniupnpd's rule. `files/etc/uci-defaults` writes the rules from einat's configured range, on a fresh configuration, behind a marker that keep.d carries (as the image's other first-boot batches).

Premise (task 2.2): on the emulator, port mapping enabled, a mapping to a LAN host's port outside einat's range carries a TCP connection and a UDP exchange from the internet, the answers leaving with the WAN's address and the mapped port, with flows offloaded; and what a mapping inside the range does. If a mapping outside the range does not carry, the cause is brought back before anything is built on it: the requirement is that it does. If one inside the range works as well, the rules stay as the package has them and this decision goes.

Seen (task 2.2): outside the range all three protocols' mappings carry, TCP and UDP, the LAN host seeing the internet host's address and the answers leaving from the WAN's, the flows offloaded. Inside the range the daemon gives a mapping as readily and nothing sent to it arrives. The decision stays.

### D3: The package's secure mode, on the LAN

`secure_mode` stays on and the daemon listens on the LAN's device alone; the `wan` zone's input policy keeps its ports from the internet as it keeps every other.

Premise (task 2.3): a request to map to another host's address is refused; from the internet's side the HTTP port is refused and a NAT-PMP request unanswered.

Seen (task 2.3): both hold. The daemon's HTTP and SSDP sockets are on every address, and the firewall is what keeps the internet from them.

### D4: Mappings put back after a firewall reload

fw4 makes its table anew at every reload, miniupnpd's chains empty among it, and reloads at every dial; the daemon is told nothing and goes on answering for mappings that no longer carry. Seen (task 2.4): after `fw4 reload`, and after a redial with its three reloads, the chains were empty, the daemon ran on with its leases, and the mapped ports were refused; a restart of the daemon wrote its rules again from the lease file.

The nftables build of the package gets a script that fw4 runs after each reload (`firewall.miniupnpd`, an `include` of type `script`, which a first-boot script of the package adds to the firewall's configuration, as the iptables build's does for fw3): it restarts the daemon if it runs (`patches/packages/`, `Upstream-Status: Pending`). The daemon has no signal that rewrites its rules, and a restart is what the protocols expect of a gateway that lost its state: NAT-PMP's and PCP's epoch starts over, and hosts renew.

Alternative considered: a table of the daemon's own, which a reload leaves alone. fw4's forward chain would still have to accept what that table translated, the daemon's accept rules being in a chain fw4 does not jump to, and LuCI's page reads the chains where they are: three components changed for what one script does.

### D5: The daemon respawned

The init script asks procd for a respawn, as the image's other daemons of the feed do (lan-services D4).

Premise (task 2.5): the daemon killed stays down. If procd starts it again as it is, the patch goes.

Seen (task 2.5): it stays down, its rules left in the firewall with nobody to expire them. The patch stays.

### D6: The sandbox's WAN address counts as public

The tests' configuration sets `ext_allow_private_ipv4`, as an operator behind an upstream router does: the emulated ISP hands out documentation addresses, which miniupnpd takes for a NAT's. It is the tests' setting alone, like the resolver's exception for the emulated internet's names.

Premise (task 2.2): without it the daemon gives no mapping on the emulated WAN.

Seen (task 2.2): it gives none, by any of the three protocols.

### D7: IPv6 pinholes by PCP

A LAN host's PCP request for a port of its own global address opens the firewall for that address and port, for the lease's time. Seen (task 2.6): a connection from the internet that was refused before the request is accepted after it, and the pinhole is there again after a restart of the daemon. Nothing is translated: einat does no NAT66, and the rule is an accept in the daemon's forward chain. The capability gets a requirement and a test for it.

### D8: LuCI's page reads the rules the daemon writes

Found by the module's page test: luci-app-upnp's backend lists the mappings from `nft list chain inet fw4 upnp_prerouting` and expects `dnat` right after a rule's port, while miniupnpd 2.3 writes a counter between them. The page lists nothing. The backend's pattern takes a rule with or without its counter (`patches/luci/`, `Upstream-Status: Pending`).

### D9: Tests

The sandbox's probe gets the three clients, from the standard library: `igd` (the SSDP search, the description, and the SOAP actions for a mapping, its removal and the external address), `natpmp` and `pcp` (a map request and its answer), with unit tests against local stand-ins. `tests/network/test_port_mapping.py` enables port mapping for its module, as an administrator does, and turns it off again; a LAN client runs the probe's server on the mapped port and the emulated internet dials the WAN's address. `tests/network/test_nat.py` keeps its tests of einat's side, which the module's own tests stand beside.

The R4S runs the network and services suites; the R6S the new module with the register's tests.
