# Spec Delta

## MODIFIED Requirements

### Requirement: Relation to the transparent proxy
Traffic entering through Tailscale or through WireGuard SHALL be split by the proxy according to the rules, the same as LAN traffic, whichever backend runs it.

#### Scenario: Tailnet device reaches a proxied target
- **WHEN** a tailnet device uses this router as its exit node and accesses a target that the rules send through the proxy
- **THEN** the traffic leaves through the proxy node

#### Scenario: WireGuard device reaches the internet
- **WHEN** a WireGuard device routes through its tunnel a target that the rules send through the proxy, and one that they send direct
- **THEN** the proxied target sees the proxy node's egress address, and the direct target the router's WAN address
