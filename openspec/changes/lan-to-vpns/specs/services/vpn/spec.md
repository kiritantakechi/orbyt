# Spec Delta

## ADDED Requirements

### Requirement: The LAN reaches the VPNs' devices
A LAN host SHALL be able to open connections, TCP and UDP alike, to a WireGuard device at its address in the tunnel and to a tailnet device at its tailnet address, through the router, as the devices of both reach the LAN's hosts.

#### Scenario: LAN host reaches a WireGuard device
- **WHEN** a LAN host opens a TCP connection and sends a UDP datagram to a connected WireGuard device's address in the tunnel
- **THEN** the device answers both

#### Scenario: LAN host reaches a tailnet device
- **WHEN** a LAN host opens a TCP connection and sends a UDP datagram to a tailnet device's address in the tailnet
- **THEN** the device answers both
