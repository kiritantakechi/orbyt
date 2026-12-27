# services/vpn Specification

## Purpose
Defines the roles of the two networking options, WireGuard and Tailscale, their placement in the firewall, and their relation to the transparent proxy.

## Requirements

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

### Requirement: The LAN reaches the VPNs' devices
A LAN host SHALL be able to open connections, TCP and UDP alike, to a WireGuard device at its address in the tunnel and to a tailnet device at its tailnet address, through the router, as the devices of both reach the LAN's hosts.

#### Scenario: LAN host reaches a WireGuard device
- **WHEN** a LAN host opens a TCP connection and sends a UDP datagram to a connected WireGuard device's address in the tunnel
- **THEN** the device answers both

#### Scenario: LAN host reaches a tailnet device
- **WHEN** a LAN host opens a TCP connection and sends a UDP datagram to a tailnet device's address in the tailnet
- **THEN** the device answers both

### Requirement: tailscaled with a VPN's capabilities alone
The router SHALL run tailscaled as root with the network's administration, raw sockets and binding low ports as its only capabilities, effective, permitted and bounding alike, and SHALL keep it from gaining another through a program it runs (no_new_privs).

#### Scenario: Inspect tailscaled's privileges
- **WHEN** the router is logged in to the tailnet with its LAN advertised
- **THEN** tailscaled runs as root with CAP_NET_ADMIN, CAP_NET_RAW and CAP_NET_BIND_SERVICE alone in its effective, permitted and bounding sets, and has no_new_privs set

### Requirement: Relation to the transparent proxy
Traffic entering through Tailscale or through WireGuard SHALL be split by the proxy according to the rules, the same as LAN traffic, whichever backend runs it.

#### Scenario: Tailnet device reaches a proxied target
- **WHEN** a tailnet device uses this router as its exit node and accesses a target that the rules send through the proxy
- **THEN** the traffic leaves through the proxy node

#### Scenario: WireGuard device reaches the internet
- **WHEN** a WireGuard device routes through its tunnel a target that the rules send through the proxy, and one that they send direct
- **THEN** the proxied target sees the proxy node's egress address, and the direct target the router's WAN address

### Requirement: Mark bit registration
The packet mark bits that Tailscale uses SHALL be registered in the mark allocation table and MUST NOT overlap with those of other components.

#### Scenario: Check the allocation table
- **WHEN** the mark check runs
- **THEN** the allocation table contains a Tailscale entry, and the check passes

### Requirement: Tailscale's state in the web interface
The web interface SHALL show Tailscale's state: whether the node is logged in and connected, its name, addresses, the routes it advertises and whether it offers itself as an exit node, each with the tailnet's approval, and each peer with its addresses, whether it is online and how it is reached.

#### Scenario: A node not logged in
- **WHEN** a logged-in administrator opens Tailscale's page on a node that is not logged in
- **THEN** it says that the node is not logged in, with Tailscale's default settings, and offers the LAN as a route to advertise

#### Scenario: A node logged in
- **WHEN** a logged-in administrator opens Tailscale's page on a node logged in to a tailnet with a peer, advertising the LAN and an exit node that the tailnet's administrator approved
- **THEN** it shows the node's addresses, the LAN route and the exit node, both approved, and the peer online

### Requirement: Tailscale from the web interface
The web interface SHALL log the node in, through a link that the tailnet's administrator opens or with an auth key, to Tailscale's control server or another one; log it out; disconnect and connect it; and change its name, the routes it advertises, its exit node offer and whether it accepts other nodes' routes. A login from the page SHALL keep the node's settings, and MUST NOT put the auth key on a command line or in the log, or leave it in a file.

#### Scenario: Logged in and out from the page
- **WHEN** an administrator logs a node in from the page through a link, which the tailnet's administrator opens, logs it out, and logs it in again with an auth key
- **THEN** the node joins the tailnet each time with the settings it had, leaves it at the logout, and the key is in no file afterwards and never in the log

#### Scenario: Settings from the page
- **WHEN** an administrator changes the node's name and its acceptance of other nodes' routes from the page, and then gives a default route or a name that is no DNS label
- **THEN** Tailscale takes the change, and refuses the route and the name

#### Scenario: Disconnected and connected from the page
- **WHEN** an administrator disconnects a logged-in node from the page, then connects it again
- **THEN** its peers no longer reach it while it is disconnected, and reach it again once it is connected, logged in throughout
