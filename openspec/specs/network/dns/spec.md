# network/dns Specification

## Purpose
Define the LAN DNS resolution architecture: `dnsmasq` serves DHCP and authoritative local `.internal` hostnames while forwarding external domain queries to the transparent proxy's loopback DNS listener for rule-based split resolution, with automatic fallback to WAN upstream resolvers.

## Requirements

### Requirement: dnsmasq remains the LAN DNS server
DHCP SHALL advertise the router's LAN IP address as the client DNS server, and `dnsmasq` SHALL answer queries for local `.internal` hostnames directly without forwarding them upstream.

#### Scenario: Query a local hostname
- **WHEN** a LAN client queries another LAN host's `<hostname>.internal` record
- **THEN** `dnsmasq` returns that host's LAN IP address directly without querying the proxy backend

### Requirement: The LAN's own domain
By default (until changed by an administrator), the router's local DNS domain SHALL be `internal` (ICANN's reserved private-use TLD). `dnsmasq` SHALL answer all queries under `.internal` authoritatively—returning `NXDOMAIN` for unallocated names—without forwarding them to either the proxy backend or WAN upstream resolvers.

#### Scenario: Query a name under internal that no host holds
- **WHEN** a LAN client queries a nonexistent `<name>.internal` hostname
- **THEN** `dnsmasq` answers `NXDOMAIN` immediately without forwarding the query to the proxy backend

### Requirement: External domains resolved by the proxy
`dnsmasq` SHALL forward all non-local DNS queries over both UDP and TCP to the active proxy backend's loopback DNS listener, which resolves them according to the proxy model's DNS routing rules.

#### Scenario: Query an external domain
- **WHEN** a LAN client queries an external domain over UDP
- **THEN** `dnsmasq` forwards the query to the proxy backend, which resolves it and returns the answer to the client

#### Scenario: Query an external domain over TCP
- **WHEN** a LAN client queries an external domain over TCP
- **THEN** `dnsmasq` forwards the TCP query to the proxy backend, which resolves it and returns the answer to the client

### Requirement: Fall back to upstream DNS without the proxy
Whenever the proxy's loopback DNS listener is unreachable or returns a resolution failure, `dnsmasq` SHALL automatically fall back to WAN-learned upstream DNS servers on the client's very first query, also while network interfaces come up or go down, so LAN DNS resolution neither drops offline nor stalls waiting for client retries.

#### Scenario: Resolve after the proxy stops
- **WHEN** a LAN client sends a single query for an external domain after the proxy backend stops
- **THEN** `dnsmasq` resolves the query via WAN upstream DNS and returns an answer immediately

#### Scenario: Resolve while the proxy's servers refuse
- **WHEN** the proxy backend is running against an unreachable upstream DNS server and a LAN client sends a single external query
- **THEN** `dnsmasq` falls back to WAN upstream DNS and returns a valid answer

#### Scenario: Resolve as an interface comes up
- **WHEN** the proxy backend is stopped and a network interface comes up in the same moment as a LAN client's single query for an external domain arrives
- **THEN** `dnsmasq` answers that query via WAN upstream DNS and keeps answering later ones

### Requirement: A rejected name stays rejected
A DNS rule of the model that rejects a query SHALL give the client an empty successful answer under either proxy backend. `dnsmasq` MUST NOT ask the WAN's resolvers for a name the proxy rejected.

#### Scenario: Query a rejected domain
- **WHEN** the model rejects a domain that the WAN's resolver knows, and a LAN client queries a name in it
- **THEN** the client gets an answer with status `NOERROR` and no records

### Requirement: Proxy DNS port not exposed
The proxy backend's DNS listener MUST bind strictly to the loopback interface and MUST NOT accept queries arriving on LAN or WAN addresses.

#### Scenario: Query the proxy's DNS port from LAN
- **WHEN** a LAN client sends a DNS packet directly to the proxy's internal DNS port on the router's LAN IP address
- **THEN** no DNS response is returned

### Requirement: DNS to private addresses reaches its server
While the transparent proxy is running, DNS queries originating on proxy-bound interfaces and addressed to private IP destinations (including the router's own LAN and bridge addresses) SHALL bypass proxy DNS hijacking and reach their target private DNS server unaltered.

#### Scenario: Resolve a container's name
- **WHEN** the transparent proxy is active and a container on the Podman bridge queries its internal container network DNS resolver for a sibling Pod hostname
- **THEN** the query reaches the bridge DNS server directly and resolves the Pod's internal IP address

#### Scenario: Query the router while the proxy runs
- **WHEN** the transparent proxy is active and a LAN client queries `<hostname>.internal` at the router's LAN IP address
- **THEN** `dnsmasq` receives and answers the query directly with the host's LAN IP without proxy interception
