# Spec Delta

## MODIFIED Requirements

### Requirement: Accept only einat-translated inbound connections
New connections forwarded from WAN to LAN SHALL be accepted only when the packet carries einat's reverse-translation mark, or when it is addressed to a public port that a LAN host had mapped to itself (network/port-mapping). Any other new connection entering from WAN with an internal destination address MUST be dropped.

#### Scenario: Inbound packet with spoofed destination
- **WHEN** a neighbor host on the WAN side directly sends a new connection whose destination is an internal IP and which is unrelated to any mapping
- **THEN** the packet is dropped, and the internal host does not receive it

#### Scenario: Inbound packet to a mapped port
- **WHEN** an external host opens a new connection to a public port that has an established mapping
- **THEN** the connection is accepted and delivered to the corresponding internal host

#### Scenario: Inbound packet to a port a host asked for
- **WHEN** an external host opens a new connection to a public port that a LAN host had mapped by a port-mapping request
- **THEN** the connection is accepted and delivered to that host
