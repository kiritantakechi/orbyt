# network/port-mapping Specification

## Purpose
Define dynamic client-requested inbound port forwarding and IPv6 pinholes via UPnP IGD, NAT-PMP, and PCP: disabled by default, restricted to self-mappings on non-privileged ports disjoint from `einat`'s NAT pool, resilient across firewall reloads and WAN redials, and manageable through LuCI.

## Requirements

### Requirement: No port mapping until enabled
Port mapping SHALL ship disabled by default: until explicitly enabled by an administrator, no port-mapping daemon SHALL run and the router SHALL neither answer UPnP, NAT-PMP, or PCP requests nor open dynamic ports.

#### Scenario: A fresh install
- **WHEN** a freshly flashed router boots with WAN connected and a LAN client broadcasts UPnP IGD discovery and sends a NAT-PMP mapping request
- **THEN** no port-mapping daemon is running and neither request receives a response

### Requirement: A LAN host maps a port for itself
When port mapping is enabled, LAN hosts SHALL be able to request dynamic public TCP or UDP port mappings targeting their own LAN IP address via UPnP IGD, NAT-PMP, and PCP. Inbound internet connections to that mapped WAN port SHALL forward to the client's internal port (with replies SNATed to the WAN IP) until the client deletes the mapping or its lease expires. Third-party mapping requests targeting another LAN host's IP MUST be rejected.

#### Scenario: Mapped by UPnP
- **WHEN** a LAN client discovers the router's UPnP IGD, maps a public TCP port to its local listener, and an external host connects to that WAN IP and port
- **THEN** the connection reaches the LAN client preserving the external client's source IP, and the IGD reports the WAN IPv4 address as its external IP

#### Scenario: Mapped by NAT-PMP
- **WHEN** a LAN client requests a public UDP mapping via NAT-PMP and an external host sends a UDP datagram to the assigned WAN port
- **THEN** the datagram reaches the LAN client and its reply egresses from the router's WAN IP address

#### Scenario: Mapped by PCP
- **WHEN** a LAN client requests a public TCP mapping via PCP and an external host connects to the assigned WAN port
- **THEN** the TCP connection reaches the LAN client

#### Scenario: Removed again
- **WHEN** the LAN client deletes an active port mapping and an external host attempts a new connection to that WAN port
- **THEN** the inbound connection is blocked and never reaches the LAN client

#### Scenario: For another host
- **WHEN** a LAN client requests a UPnP port mapping forwarding to a different LAN host's IP address
- **THEN** the daemon rejects the request and creates no port mapping

### Requirement: An IPv6 host opens a port of its own
When port mapping is enabled, a LAN host SHALL be able to request PCP IPv6 firewall pinholes for unprivileged ports (`>= 1024`) on its own global IPv6 address, permitting direct untranslated inbound connections solely to that leased `(address, protocol, port)` tuple while continuing to block unleased ports and rejecting privileged ports (`< 1024`).

#### Scenario: A pinhole by PCP
- **WHEN** a LAN client requests an IPv6 TCP pinhole (`>= 1024`) for its own global IPv6 address via PCP and an external host connects both to that leased port and to an unleased sibling port
- **THEN** the connection to the leased port (previously blocked) succeeds while the connection to the unleased port is rejected

#### Scenario: A low port by PCP
- **WHEN** a LAN client listening on TCP port `80` requests a PCP IPv6 pinhole for port `80` on its global IPv6 address
- **THEN** the daemon rejects the request as unauthorized and external connections to port `80` remain blocked

### Requirement: Mapped ports stay clear of the NAT's own
Dynamic port mappings MUST NOT allocate external ports below `1024` or inside `einat`'s configured full-cone NAT port pool, either rejecting conflicting requests or assigning an available port outside both reserved ranges.

#### Scenario: A port of the NAT's range
- **WHEN** a LAN client requests a specific UPnP external port falling inside `einat`'s public port pool
- **THEN** the UPnP request is rejected while `einat` mappings inside that pool continue operating normally

### Requirement: Asked from the LAN alone
The router SHALL accept UPnP, NAT-PMP, and PCP requests exclusively from LAN interfaces; all port-mapping control sockets (HTTP/SOAP, SSDP, and NAT-PMP/PCP UDP ports) MUST be unreachable from WAN.

#### Scenario: From the WAN
- **WHEN** an external host on WAN probes the mapping daemon's HTTP port and sends a NAT-PMP UDP request
- **THEN** the TCP connection is refused/dropped and the UDP request receives no reply

### Requirement: Mappings outlast firewall reloads and redials
Active port-mapping leases SHALL remain functional until lease expiration across `fw4` firewall reloads and across WAN PPPoE redials (automatically binding to the updated WAN public IP address).

#### Scenario: After a firewall reload
- **WHEN** `fw4` reloads while a dynamic port mapping is active and an external host connects to the mapped WAN port
- **THEN** the inbound connection still forwards to the LAN client

#### Scenario: After a redial
- **WHEN** WAN redials onto a new public IPv4 address while a mapping lease is active and an external host connects to the mapped port at the new WAN IP
- **THEN** the inbound connection forwards to the LAN client

### Requirement: The mapping daemon restarted when it ends
While port mapping is enabled, unexpected termination of the port-mapping daemon SHALL trigger automatic respawn while preserving active port mappings already granted.

#### Scenario: The daemon killed
- **WHEN** the port-mapping daemon is killed mid-lease while an active mapping exists
- **THEN** `procd` restarts the daemon and external connections to the previously mapped port continue reaching the LAN client

### Requirement: Port mapping in the web interface
LuCI SHALL include a localized port-mapping page (with full Simplified Chinese support) exposing daemon configuration and a live table of active leases. Deleting an individual lease from the page SHALL close strictly that mapped port while leaving all other active leases intact regardless of intervening client lease renewals.

#### Scenario: The page and its mappings
- **WHEN** an authenticated administrator opens the LuCI port-mapping page while an active lease exists
- **THEN** the page renders and lists the active mapping's protocol, external/internal ports, and client LAN address

#### Scenario: A mapping deleted
- **WHEN** a LAN client creates two port mappings, renews the first lease, and the administrator deletes the first mapping from LuCI
- **THEN** external connections to the first port are blocked while external connections to the second port continue succeeding
