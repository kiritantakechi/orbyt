# network/port-mapping Specification

## Purpose

Defines the ports the router opens on a LAN host's request, by UPnP IGD, NAT-PMP and PCP: when the router answers such requests, for whom and for which ports, from where, how long a mapping lasts, and the mappings in the web interface.

## Requirements

### Requirement: No port mapping until enabled
The image SHALL start with port mapping off: the router SHALL answer no UPnP, NAT-PMP or PCP request and open no port on one until the administrator enables it.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted and dialed in, and a LAN host looks for an IGD and asks for a port by NAT-PMP
- **THEN** nothing answers, and no mapping daemon runs

### Requirement: A LAN host maps a port for itself
With port mapping enabled, a LAN host SHALL be able to ask for a public port to one of its own, for TCP or UDP, by UPnP IGD, by NAT-PMP and by PCP. A new connection from the internet to that port of the WAN's address SHALL reach the host's port, and its answers SHALL leave with the WAN's address. Once the host has removed the mapping, or its lease has run out, the port SHALL be closed again. A request for a port to another host's address SHALL be refused.

#### Scenario: Mapped by UPnP
- **WHEN** a LAN host finds the router's IGD and adds a mapping of a public TCP port to a port it listens on, and a host on the internet connects to that port of the WAN's address
- **THEN** the connection reaches the LAN host, which sees the internet host's address, and the IGD reports the WAN's address as its external one

#### Scenario: Mapped by NAT-PMP
- **WHEN** a LAN host asks the router by NAT-PMP for a public UDP port to a port it listens on, and a host on the internet sends to the port it was given
- **THEN** the datagram reaches the LAN host, and its answer comes back from the WAN's address

#### Scenario: Mapped by PCP
- **WHEN** a LAN host asks the router by PCP for a public TCP port to a port it listens on, and a host on the internet connects to the port it was given
- **THEN** the connection reaches the LAN host

#### Scenario: Removed again
- **WHEN** the LAN host removes a mapping it added, and a host on the internet connects to the port again
- **THEN** the connection does not reach the LAN host

#### Scenario: For another host
- **WHEN** a LAN host asks by UPnP for a public port to a port of another LAN host's address
- **THEN** the request is refused, and no mapping is added

### Requirement: An IPv6 host opens a port of its own
With port mapping enabled, a LAN host SHALL be able to ask by PCP for a port of its own global IPv6 address, from 1024 up, to be reached from the internet: a new connection to that address and port SHALL then be let through, untranslated, and a connection to any other port of it refused as before. A request for a port below 1024 SHALL be refused, as over IPv4.

#### Scenario: A pinhole by PCP
- **WHEN** a LAN host asks the router by PCP over IPv6 for a TCP port of its own global address, and a host on the internet connects to that address and port, and to another port of it
- **THEN** the first connection reaches the LAN host, which was refused before the request, and the second is refused

#### Scenario: A low port by PCP
- **WHEN** a LAN host that serves TCP port 80 asks the router by PCP over IPv6 for that port of its own global address, and a host on the internet connects to it
- **THEN** the request is refused as not authorized, and the connection does not reach the LAN host

### Requirement: Mapped ports stay clear of the NAT's own
A host SHALL NOT be given a public port within the range einat translates into, nor a port below 1024: such a request SHALL be refused or answered with a port outside both.

#### Scenario: A port of the NAT's range
- **WHEN** a LAN host asks by UPnP for a public port within einat's range
- **THEN** the request is refused, and einat's mappings in that range work as before

### Requirement: Asked from the LAN alone
The router SHALL answer port-mapping requests from the LAN alone. Its mapping daemon's ports MUST NOT be reachable from the WAN.

#### Scenario: From the WAN
- **WHEN** the daemon's HTTP port is accessed, and a NAT-PMP request sent, from the WAN side
- **THEN** the connection is refused and the request gets no answer

### Requirement: Mappings outlast firewall reloads and redials
A mapping a host was given SHALL carry connections for as long as its lease lasts: through a reload of the firewall, and, after the WAN has dialed in anew, at the WAN's new address.

#### Scenario: After a firewall reload
- **WHEN** the firewall is reloaded while a mapping exists, and a host on the internet connects to the mapped port
- **THEN** the connection reaches the LAN host

#### Scenario: After a redial
- **WHEN** the WAN dials in anew and gets another address while a mapping exists, and a host on the internet connects to the mapped port of the new address
- **THEN** the connection reaches the LAN host

### Requirement: The mapping daemon restarted when it ends
The router SHALL start the mapping daemon again when it ends unexpectedly while port mapping is enabled, with the mappings it had given.

#### Scenario: The daemon killed
- **WHEN** the mapping daemon is killed while a mapping exists
- **THEN** a daemon runs again, and a host on the internet still reaches the LAN host at the mapped port

### Requirement: Port mapping in the web interface
The web interface SHALL offer a page for port mapping, in Simplified Chinese when that is the interface's language, with its configuration and the mappings in force. Deleting one of them there SHALL close its port and leave every other mapping, whatever hosts have renewed since.

#### Scenario: The page and its mappings
- **WHEN** a logged-in administrator opens the page while a mapping exists
- **THEN** the page is there, and its source lists the mapping with its ports and the host's address

#### Scenario: A mapping deleted
- **WHEN** a LAN host has mapped two ports and then renewed the first, and the administrator deletes the first
- **THEN** a host on the internet still reaches the LAN host at the second port, and no longer at the first
