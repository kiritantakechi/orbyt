# Spec Delta

## MODIFIED Requirements

### Requirement: The router's lifelines go direct
Whatever the configuration's rules say, the traffic of the router's DHCP clients, its time sync, its DNS forwarder, its Tailscale daemon and its Cloudflare tunnel's connector SHALL go direct, and so SHALL each WireGuard interface's own packets, which carry honk's bypass mark, so that the router stays online, on time, resolving names and reachable while the proxy is not. Traffic without that mark, a LAN host's among it, SHALL go by the rules from any port.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** honk runs with rules that send every target through the proxy, and each lifeline's process, and the WireGuard interface, reach an external target
- **THEN** the target sees the router's WAN address as the source of each

#### Scenario: A WireGuard listen port changed
- **WHEN** the WireGuard interface's listen port is changed in the network configuration while honk runs with rules that send every target through the proxy
- **THEN** the interface's packets from the new port go direct

#### Scenario: A LAN host on WireGuard's port
- **WHEN** a LAN host sends UDP from WireGuard's listen port to a target the rules send through the proxy
- **THEN** the datagram is not sent direct
