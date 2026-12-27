# network/dns Specification

## Purpose
Define the LAN DNS path: dnsmasq handles DHCP and local hostnames, and queries for external domains go to the transparent proxy, which performs the resolution that domain-based splitting needs.

## Requirements

### Requirement: dnsmasq remains the LAN DNS server
DHCP SHALL hand out the router's LAN address to clients as the DNS server. Queries for local hostnames (`.internal`) SHALL be answered by dnsmasq itself.

#### Scenario: Query a local hostname
- **WHEN** a LAN client queries another client's `<hostname>.internal`
- **THEN** it gets the other client's LAN address, and the query does not go through the proxy's backend

### Requirement: The LAN's own domain
The LAN's domain SHALL be `internal`, the top-level domain ICANN reserved for private use, until an administrator chooses another: dnsmasq SHALL answer every name under it itself, a name no host holds with NXDOMAIN, and ask neither the proxy's backend nor the WAN's resolvers.

#### Scenario: Query a name under internal that no host holds
- **WHEN** a LAN client queries a name under `internal` that no host holds
- **THEN** dnsmasq answers NXDOMAIN, and the backend did not resolve the name

### Requirement: External domains resolved by the proxy
dnsmasq SHALL forward all non-local queries to the proxy's DNS listener on the loopback address, over UDP and over TCP alike, and the backend resolves them according to the model's DNS rules.

#### Scenario: Query an external domain
- **WHEN** a LAN client queries an external domain
- **THEN** the query is forwarded to the backend, which resolved the name, and the client gets a result

#### Scenario: Query an external domain over TCP
- **WHEN** a LAN client queries an external domain over TCP
- **THEN** dnsmasq forwards the query to the backend over TCP, the backend resolved the name, and the client gets a result

### Requirement: Fall back to upstream DNS without the proxy
When the proxy's DNS listener is unavailable, or answers that it cannot resolve a name, dnsmasq SHALL resolve with the upstream DNS obtained on WAN, at the client's first query, so the LAN is neither cut off nor made to wait for its clients' timeouts.

#### Scenario: Resolve after the proxy stops
- **WHEN** a LAN client queries an external domain, once, after the backend is stopped
- **THEN** it still gets a result

#### Scenario: Resolve while the proxy's servers refuse
- **WHEN** the backend runs with a DNS server that nothing listens on, and a LAN client queries an external domain, once
- **THEN** it gets a result

### Requirement: Proxy DNS port not exposed
The proxy's DNS listener MUST bind only to the loopback address, and it MUST NOT be reachable from LAN or WAN.

#### Scenario: Query the proxy's DNS port from LAN
- **WHEN** a LAN client sends a query to the proxy's DNS port on the router's LAN address
- **THEN** the query gets no response

### Requirement: DNS to private addresses reaches its server
A DNS query from a bound interface addressed to a private address, the router's own included, SHALL reach the server at that address unchanged, while the proxy runs.

#### Scenario: Resolve a container's name
- **WHEN** the proxy runs and a container on the container bridge resolves its Pod's name through its network's resolver
- **THEN** it gets the Pod's address

#### Scenario: Query the router while the proxy runs
- **WHEN** the proxy runs and a LAN client queries `<hostname>.internal` at the router's LAN address
- **THEN** dnsmasq answers with that client's LAN address, and the backend did not resolve the name
