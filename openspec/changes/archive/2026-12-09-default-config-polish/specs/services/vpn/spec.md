# Spec Delta

## MODIFIED Requirements

### Requirement: WireGuard remote access
The firmware SHALL provide in-kernel WireGuard so that remote devices can connect home and access the LAN, and the router SHALL answer their DNS queries at its own address in the tunnel, for the LAN's names too. The WireGuard private key and peer configuration MUST NOT be preset in the image.

#### Scenario: Remote device connects
- **WHEN** a configured remote device connects to the router over WireGuard
- **THEN** it can reach hosts on the LAN, but cannot reach router services that are open only to the LAN (such as SMB)

#### Scenario: Remote device resolves a LAN name
- **WHEN** a connected remote device asks the router's address in the tunnel for the name of a LAN host
- **THEN** it gets the host's LAN address

### Requirement: Tailscale networking
The firmware SHALL provide Tailscale and SHALL be able to advertise the LAN subnet as a subnet route, and the router SHALL answer the DNS queries of the tailnet's devices at its LAN address, for the LAN's names too. Tailscale's firewall rules SHALL use nftables. Authentication credentials MUST NOT be preset in the image.

#### Scenario: Reach the LAN via subnet route
- **WHEN** another device in the tailnet accesses a host on the LAN
- **THEN** the access succeeds through this router's subnet route

#### Scenario: Resolve a LAN name through the subnet route
- **WHEN** another device in the tailnet asks the router's LAN address, through the subnet route, for the name of a LAN host
- **THEN** it gets the host's LAN address
