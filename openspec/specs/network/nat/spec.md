# network/nat Specification

## Purpose
Implement IPv4 full-cone NAT with einat on the PPPoE WAN interface; use a mark to accept only inbound connections that einat reverse-translated; fall back automatically to kernel masquerade when einat is unavailable.

## Requirements

### Requirement: Full-cone NAT44
IPv4 TCP, UDP, and ICMP traffic from the LAN SHALL be translated by einat, with both mapping and filtering independent of the external endpoint (EIM + EIF).

#### Scenario: Endpoint-independent mapping
- **WHEN** the same internal socket accesses two different external addresses in turn
- **THEN** both external addresses see the same public port

#### Scenario: Endpoint-independent filtering
- **WHEN** after the mapping is established, an external address that was never contacted sends a packet to that public port
- **THEN** the packet is delivered to the corresponding internal socket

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

### Requirement: Other protocols still use masquerade
IPv4 protocols other than TCP, UDP, and ICMP SHALL continue to be translated by kernel masquerade.

#### Scenario: IPsec ESP traffic
- **WHEN** a LAN client establishes an IPsec tunnel that uses ESP
- **THEN** ESP packets leave with the router's WAN address, and ESP packets sent back by the peer reach the client

### Requirement: Fall back to masquerade when einat stops
Kernel masquerade SHALL translate the LAN's TCP, UDP and ICMP wherever einat does not: on einat's interface as soon as einat has ended, however it ended and without a reload of the firewall, and on every other interface of the WAN zone at any time. The rule that accepts inbound new connections by mark SHALL take effect only while einat runs. einat SHALL be started again however often it ends.

#### Scenario: Stop einat
- **WHEN** a LAN client accesses external networks after the einat service is stopped
- **THEN** access succeeds, translation is done by masquerade instead, and inbound new connections are no longer accepted

#### Scenario: einat killed
- **WHEN** einat is killed
- **THEN** what kept the LAN's traffic from masquerade is gone before procd starts einat again, and full-cone translation is back once it has

#### Scenario: Another WAN interface
- **WHEN** einat runs for an interface other than the one the WAN uses, as with a WAN on DHCP, and a LAN client accesses external networks
- **THEN** access succeeds, translated by masquerade

#### Scenario: The firewall stopped and started
- **WHEN** an administrator stops the firewall and starts it again while einat runs
- **THEN** einat goes on translating the LAN's traffic, which skips masquerade as before

### Requirement: Port range isolated from local ports
The public port range that einat uses MUST NOT overlap the local ephemeral port range. Connections originated by the router itself MUST NOT have their ports rewritten by einat.

#### Scenario: Local connections not rewritten
- **WHEN** the router itself opens an outbound TCP connection
- **THEN** the source port seen externally is the local socket's port, not rewritten by einat

### Requirement: No IPv6 translation
einat MUST NOT perform any address translation on IPv6.

#### Scenario: LAN reaches external hosts over IPv6
- **WHEN** a LAN client accesses an external host over IPv6
- **THEN** the external host sees the client's own global IPv6 address as the source

### Requirement: Automatic recovery after redial
After a PPPoE redial, a re-created WAN interface, or a change of public address, einat SHALL re-attach within 60 seconds and restore full-cone behavior.

#### Scenario: Redial after PPPoE disconnect
- **WHEN** PPPoE disconnects and redials successfully
- **THEN** within 60 seconds, new connections again behave as full-cone NAT

### Requirement: Register a health check
einat SHALL register a check with the health check. While einat starts at boot, the check passes only when the einat process is running and, if the WAN interface is connected, einat is attached to it and what it translates skips masquerade. A WAN interface that is missing or not yet connected (for example, while PPPoE is still logging in) MUST NOT cause the check to fail. Otherwise the check passes.

#### Scenario: PPPoE not yet connected
- **WHEN** the health check runs while einat is running but the pppoe-wan interface does not exist yet
- **THEN** the einat check passes

#### Scenario: einat turned off
- **WHEN** einat is stopped and its service disabled, or its configuration turns it off
- **THEN** the einat check passes

### Requirement: The NAT in the web interface
The web interface SHALL show whether einat runs and whether it sits on the WAN interface, with its public port range and inbound mark, and SHALL offer its interface and port range as settings, refusing a range that overlaps the local ephemeral ports. The mark SHALL be shown and not changed: the firewall's rules and the mark allocation table name it.

#### Scenario: The NAT's page
- **WHEN** a logged-in administrator opens the NAT's page while the WAN is connected
- **THEN** it shows einat running and attached to the WAN interface, with its port range and mark

#### Scenario: A range over the ephemeral ports
- **WHEN** the administrator enters, on the NAT's page, a port range that overlaps the local ephemeral ports
- **THEN** the page refuses to save it
