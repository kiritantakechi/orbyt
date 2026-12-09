# Spec Delta

## MODIFIED Requirements

### Requirement: An IPv6 host opens a port of its own
With port mapping enabled, a LAN host SHALL be able to ask by PCP for a port of its own global IPv6 address, from 1024 up, to be reached from the internet: a new connection to that address and port SHALL then be let through, untranslated, and a connection to any other port of it refused as before. A request for a port below 1024 SHALL be refused, as over IPv4.

#### Scenario: A pinhole by PCP
- **WHEN** a LAN host asks the router by PCP over IPv6 for a TCP port of its own global address, and a host on the internet connects to that address and port, and to another port of it
- **THEN** the first connection reaches the LAN host, which was refused before the request, and the second is refused

#### Scenario: A low port by PCP
- **WHEN** a LAN host that serves TCP port 80 asks the router by PCP over IPv6 for that port of its own global address, and a host on the internet connects to it
- **THEN** the request is refused as not authorized, and the connection does not reach the LAN host
