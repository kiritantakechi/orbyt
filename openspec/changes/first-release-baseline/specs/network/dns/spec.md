# Spec Delta

## ADDED Requirements

### Requirement: The LAN's own domain
The LAN's domain SHALL be `internal`, the top-level domain ICANN reserved for private use, until an administrator chooses another: dnsmasq SHALL answer every name under it itself, a name no host holds with NXDOMAIN, and ask neither the proxy's backend nor the WAN's resolvers.

#### Scenario: Query a name under internal that no host holds
- **WHEN** a LAN client queries a name under `internal` that no host holds
- **THEN** dnsmasq answers NXDOMAIN, and the backend did not resolve the name

## REMOVED Requirements

### Requirement: The LAN's names under internal
**Reason**: No release ever held dnsmasq's default domain `lan`, so no configuration has to move from it.
**Migration**: "The LAN's own domain" keeps the domain and its answers.
