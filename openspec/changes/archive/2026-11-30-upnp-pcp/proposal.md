# Proposal

## Why

The router's NAT is full cone: once a LAN host has sent from a port, anyone may answer at the public port einat gave it. That serves a peer that has dialed out, and not a host that waits to be dialed first on a port it must name beforehand, a game console that checks for an "open" NAT or a file-sharing client that announces its port: those ask the router for a port, by UPnP IGD or by PCP and its predecessor NAT-PMP, and the router answers none of the three. miniupnpd in OpenWrt's feed speaks all three and writes its mappings as nftables rules. On this image the translation itself is einat's, at the WAN's tc hooks, with a range of public ports of its own; the firewall is reloaded at every dial, with its table made anew; and the feed's packages have shown a habit of not being restarted when they end.

## What Changes

- **Port mapping on request, in the image**: miniupnpd (its nftables build) and LuCI's page for it (luci-app-upnp), off as the package has it: nothing listens and no host can open a port until the administrator turns it on.
- **Mappings beside einat's ports** (premise to be seen on the emulator first: that a mapped port outside einat's range carries a connection in from the internet and its answers out, and what happens inside the range): the ports a host may ask for exclude einat's public range, which einat alone hands out.
- **A host maps for itself alone, from the LAN alone**: the package's secure mode stays on, the daemon listens on the LAN, and the internet reaches none of its ports.
- **Mappings that outlast a firewall reload and a redial** (premise to be seen first: that a reload of the firewall, as every dial brings one, empties the daemon's chains while the daemon goes on believing in its mappings): a mapping a host was given carries traffic for as long as its lease says, on the WAN's new address after a redial.
- **The daemon restarted when it ends** (premise to be seen first).
- **IPv6 pinholes by PCP** (seen on the emulator): a LAN host's PCP request opens the firewall for a port of its own global address.
- **Tests**: a LAN client that asks as a console and a file-sharing client do (UPnP IGD over SSDP and SOAP, NAT-PMP and PCP, from the standard library among the sandbox's probes), and the emulated internet dialing the mapped port.

## Capabilities

### New Capabilities
- `network/port-mapping`: ports opened on a LAN host's request by UPnP IGD, NAT-PMP and PCP: off until enabled, for the asking host alone, outside the NAT's own ports, from the LAN alone, lasting through firewall reloads and redials, the daemon restarted when it ends, and the mappings in the web interface.

### Modified Capabilities
- `network/nat`: "Accept only einat-translated inbound connections" also accepts a new connection to a port a LAN host had mapped.

## Impact

- `config/services.seed`: miniupnpd-nftables, luci-app-upnp (its Simplified Chinese strings follow LuCI's language setting).
- `files/etc/uci-defaults/`: the port-mapping defaults (the ports a host may ask for, around einat's range).
- `patches/packages/`: what the premises call for in miniupnpd's init script and hooks (its mappings after a firewall reload, a respawn), each written up in `docs/patches.md`; `patches/luci/`: the page's backend reading the rules the daemon writes. The register of reviewed warnings for what the new packages bring.
- Tests: `tests/network/test_port_mapping.py`; an IGD client and a NAT-PMP/PCP client among the sandbox's probes, with unit tests; `tests/network/test_nat.py` where the modified requirement is tested.
- `docs/services.md`: turning port mapping on, what a host may ask for, how it sits beside the full-cone NAT.
- CI: the seed's new packages move the host-toolchain key again, within the stack's one release verification; the change itself is verified locally.
