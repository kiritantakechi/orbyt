# Spec Delta

## MODIFIED Requirements

### Requirement: The router's lifelines go direct
Regardless of user routing rules, critical router control-plane traffic—DHCP/DHCPv6 clients, NTP time sync, `dnsmasq` upstream queries, `tailscaled`, `derper`, `cloudflared`, and `wg0` encrypted WireGuard transport packets carrying the proxy-bypass packet mark—SHALL always egress directly over WAN so connectivity, time, DNS, and remote access survive broken proxy nodes. Unmarked traffic (including LAN packets spoofing WireGuard's UDP port) SHALL still follow proxy rules.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** routing rules proxy all destinations (`0.0.0.0/0` and `::/0`) and each lifeline daemon plus `wg0` contacts an external endpoint
- **THEN** the external endpoint observes the router's direct WAN IP for every lifeline flow

#### Scenario: A WireGuard listen port changed
- **WHEN** `wg0`'s UDP listen port is changed in UCI network config while catch-all proxy rules are active
- **THEN** `wg0`'s outer encrypted UDP packets from the new port still bypass the proxy directly

#### Scenario: A LAN host on WireGuard's port
- **WHEN** a LAN host sends UDP packets using `wg0`'s listen port as its source port toward a proxied destination
- **THEN** those unmarked LAN packets do not bypass the proxy
