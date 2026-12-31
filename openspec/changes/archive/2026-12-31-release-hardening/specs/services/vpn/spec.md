# Spec Delta

## MODIFIED Requirements

### Requirement: Relation to the transparent proxy
Traffic ingressing via `tailscale0` (exit-node traffic) or `wg0` SHALL undergo transparent-proxy rule splitting identically to LAN traffic under either proxy backend. Connections between the VPNs, the LAN, and the router SHALL stay with kernel routing and the firewall whatever the rules say.

#### Scenario: Tailnet device reaches a proxied target
- **WHEN** a remote tailnet peer routes internet traffic through this router as an exit node toward a proxied destination
- **THEN** the flow egresses through the configured proxy node

#### Scenario: WireGuard device reaches the internet
- **WHEN** a WireGuard peer routes traffic through `wg0` toward both a proxied target and a `direct` target
- **THEN** the proxied target observes the proxy node's egress IP while the `direct` target observes the router's WAN IP

#### Scenario: A direct domain named to a private address
- **WHEN** a rule sends a domain `direct` and that domain is requested by a LAN client at a WireGuard and a tailnet peer's address, and by both peers at a LAN host's and the router's address
- **THEN** the LAN client and the peers reach each other, and the router refuses the peers as it does without a proxy
