# network/nat Specification

## Purpose
Provide eBPF-accelerated IPv4 full-cone NAT (`einat`) on the WAN interface, accept unsolicited inbound WAN-to-LAN flows strictly when marked by `einat` reverse translation (or explicit port mappings), and fall back seamlessly to kernel `nftables` masquerade whenever `einat` is inactive.

## Requirements

### Requirement: Full-cone NAT44
Outbound IPv4 TCP, UDP, and ICMP traffic from the LAN SHALL undergo `einat` translation with both endpoint-independent mapping (EIM) and endpoint-independent filtering (EIF).

#### Scenario: Endpoint-independent mapping
- **WHEN** one internal LAN socket sends packets sequentially to two distinct external IP addresses
- **THEN** both external peers observe the exact same translated public source port

#### Scenario: Endpoint-independent filtering
- **WHEN** an external host that the internal socket never contacted sends a packet to that mapped public port
- **THEN** `einat` translates and delivers the packet to the internal LAN socket

### Requirement: Accept only einat-translated inbound connections
New WAN-to-LAN forwarded IPv4 connections SHALL be accepted by the firewall strictly when the packet carries `einat`'s reverse-translation packet mark or matches an active dynamic port mapping (`network/port-mapping`). All other unsolicited WAN packets targeting private LAN addresses MUST be dropped.

#### Scenario: Inbound packet with spoofed destination
- **WHEN** an adjacent host on the WAN link sends an unsolicited new connection addressed directly to an internal LAN IP with no active mapping
- **THEN** the firewall drops the packet before reaching the LAN host

#### Scenario: Inbound packet to a mapped port
- **WHEN** an external host initiates a new connection to a public WAN port holding an active `einat` mapping
- **THEN** `einat` marks and reverse-translates the packet and the firewall forwards it to the internal host

#### Scenario: Inbound packet to a port a host asked for
- **WHEN** an external host connects to a public WAN port opened via UPnP/NAT-PMP/PCP by a LAN client
- **THEN** the firewall accepts and forwards the connection to that LAN client

### Requirement: Other protocols still use masquerade
IPv4 transport protocols other than TCP, UDP, and ICMP SHALL bypass `einat` and continue using standard kernel `nftables` masquerade.

#### Scenario: IPsec ESP traffic
- **WHEN** a LAN client establishes an IPsec tunnel carrying raw ESP packets
- **THEN** outbound ESP packets masquerade behind the router's WAN IP and return ESP packets reach the LAN client

### Requirement: Fall back to masquerade when einat stops
Kernel `nftables` masquerade SHALL automatically translate LAN TCP, UDP, and ICMP traffic whenever `einat` is not actively translating on the egress interface—taking over immediately without a firewall reload if `einat` exits or crashes, and handling any secondary WAN-zone interfaces not bound by `einat`. Inbound mark-acceptance rules SHALL apply strictly while `einat` is running, and `procd` SHALL respawn `einat` automatically across crashes.

#### Scenario: Stop einat
- **WHEN** a LAN client opens outbound connections after the `einat` service is manually stopped
- **THEN** outbound connectivity continues seamlessly via kernel masquerade while unsolicited inbound full-cone connections are rejected

#### Scenario: einat killed
- **WHEN** the `einat` daemon is terminated abruptly with `SIGKILL`
- **THEN** masquerade-bypass state clears immediately before `procd` respawns `einat`, and full-cone NAT resumes once the respawned process attaches

#### Scenario: Another WAN interface
- **WHEN** `einat` is configured for `pppoe-wan` while active WAN traffic egresses a different WAN-zone interface (such as DHCP `wan`)
- **THEN** LAN clients retain full outbound internet connectivity via kernel masquerade

#### Scenario: The firewall stopped and started
- **WHEN** an administrator stops and restarts the `fw4` firewall service while `einat` remains running
- **THEN** `einat` continues full-cone translation and translated packets continue bypassing kernel masquerade

### Requirement: Port range isolated from local ports
`einat`'s external NAT port pool MUST NOT overlap the kernel's local ephemeral port range, and connections originated by the router itself MUST NOT have their source ports rewritten by `einat`.

#### Scenario: Local connections not rewritten
- **WHEN** a process on the router opens a direct outbound TCP connection over WAN
- **THEN** the external peer sees the local socket's original ephemeral source port unaltered by `einat`

### Requirement: No IPv6 translation
`einat` MUST NOT perform NAT or address/port translation on IPv6 traffic.

#### Scenario: LAN reaches external hosts over IPv6
- **WHEN** a LAN client connects to an external IPv6 host
- **THEN** the external host observes the LAN client's own global IPv6 address as the packet source

### Requirement: Automatic recovery after redial
Following a PPPoE redial, WAN netdev recreation, or public WAN IPv4 address change, `einat` SHALL automatically reattach and restore full-cone NAT behavior within 60 seconds.

#### Scenario: Redial after PPPoE disconnect
- **WHEN** the PPPoE WAN session drops and establishes a new session
- **THEN** new LAN connections resume full-cone NAT behavior within 60 seconds

### Requirement: Register a health check
`einat` SHALL register a component health check that passes immediately whenever `einat` is administratively disabled. When enabled at boot, the check SHALL verify that the `einat` daemon is running and—once the configured WAN interface is up with an address—that `einat` is attached and masquerade bypass is active; an absent or still-connecting WAN interface (such as mid-dial PPPoE) MUST NOT fail the check.

#### Scenario: PPPoE not yet connected
- **WHEN** `orbyt-healthcheck` runs while `einat` is up but `pppoe-wan` has not yet appeared
- **THEN** the `einat` health check passes

#### Scenario: einat turned off
- **WHEN** `einat` is stopped and disabled at boot or disabled in UCI configuration
- **THEN** the `einat` health check passes

### Requirement: The NAT in the web interface
LuCI SHALL provide a dedicated NAT page displaying whether `einat` is running and attached to the WAN interface along with its active public port range and read-only inbound packet mark (fixed by `config/marks.tsv` and firewall rules). Administrators SHALL be able to configure the target interface and external port range, with validation rejecting any port range overlapping the kernel's local ephemeral ports.

#### Scenario: The NAT's page
- **WHEN** an authenticated administrator opens the LuCI NAT page while WAN is connected
- **THEN** the page reports `einat` running and attached to the WAN interface alongside its configured port range and inbound mark

#### Scenario: A range over the ephemeral ports
- **WHEN** an administrator submits a public port range overlapping the local ephemeral port range on the LuCI NAT page
- **THEN** validation rejects the overlapping range and refuses to save it
