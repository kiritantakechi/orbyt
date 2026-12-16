# Spec Delta

## MODIFIED Requirements

### Requirement: dnsmasq remains the LAN DNS server
DHCP SHALL hand out the router's LAN address to clients as the DNS server. Queries for local hostnames (`.internal`) SHALL be answered by dnsmasq itself.

#### Scenario: Query a local hostname
- **WHEN** a LAN client queries another client's `<hostname>.internal`
- **THEN** it gets the other client's LAN address, and the query does not go through honk

### Requirement: DNS to private addresses reaches its server
A DNS query from a bound interface addressed to a private address, the router's own included, SHALL reach the server at that address unchanged, while honk runs.

#### Scenario: Resolve a container's name
- **WHEN** honk runs and a container on the container bridge resolves its Pod's name through its network's resolver
- **THEN** it gets the Pod's address

#### Scenario: Query the router while the proxy runs
- **WHEN** honk runs and a LAN client queries `<hostname>.internal` at the router's LAN address
- **THEN** dnsmasq answers with that client's LAN address, and honk's DNS cache does not hold the name

## ADDED Requirements

### Requirement: The LAN's names under internal
The LAN's domain SHALL be `internal`, the top-level domain ICANN reserved for private use: dnsmasq SHALL answer every name under it itself, a name no host holds with NXDOMAIN, and ask neither honk nor the WAN's resolvers. A configuration that holds dnsmasq's default domain `lan` SHALL take `internal` at the image's first boot, an upgraded one as a fresh one; a domain an administrator chose SHALL stay.

#### Scenario: Query a name under internal that no host holds
- **WHEN** a LAN client queries a name under `internal` that no host holds
- **THEN** dnsmasq answers NXDOMAIN, and honk's DNS cache does not hold the name

#### Scenario: An upgrade from the domain lan
- **WHEN** the image's defaults run over a configuration that holds dnsmasq's default domain `lan`, as an earlier release left it, and over one whose domain an administrator chose
- **THEN** the first's domain, and the one dnsmasq answers alone, become `internal`, and the second's stay as chosen
