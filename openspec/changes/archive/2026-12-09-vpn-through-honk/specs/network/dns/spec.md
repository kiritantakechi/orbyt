# Spec Delta

## MODIFIED Requirements

### Requirement: External domains resolved by the proxy
dnsmasq SHALL forward all non-local queries to honk's DNS listener on the loopback address, over UDP and over TCP alike, and honk resolves them according to its upstream rules.

#### Scenario: Query an external domain
- **WHEN** a LAN client queries an external domain
- **THEN** the query is forwarded to honk, honk's DNS cache holds the name, and the client gets a result

#### Scenario: Query an external domain over TCP
- **WHEN** a LAN client queries an external domain over TCP
- **THEN** dnsmasq forwards the query to honk over TCP, honk's DNS cache holds the name, and the client gets a result
