# Spec Delta

## ADDED Requirements

### Requirement: Reached from the LAN and the VPNs
A container SHALL be reachable at its address on the container network from the LAN, from WireGuard devices and from tailnet devices (through a subnet route for that network that the router advertises; the router as their exit node keeps its own networks from them), as a LAN host is. Containers MUST NOT open connections to the LAN.

#### Scenario: WireGuard device reaches a container
- **WHEN** a WireGuard device routes a container's address through its tunnel and opens it
- **THEN** the container answers

#### Scenario: Tailnet device reaches a container
- **WHEN** a tailnet device takes the container network's subnet route through this router and opens a container's address
- **THEN** the container answers
