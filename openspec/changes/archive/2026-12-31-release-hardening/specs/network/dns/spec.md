# Spec Delta

## ADDED Requirements

### Requirement: A rejected name stays rejected
A DNS rule of the model that rejects a query SHALL give the client an empty successful answer under either proxy backend. `dnsmasq` MUST NOT ask the WAN's resolvers for a name the proxy rejected.

#### Scenario: Query a rejected domain
- **WHEN** the model rejects a domain that the WAN's resolver knows, and a LAN client queries a name in it
- **THEN** the client gets an answer with status `NOERROR` and no records
