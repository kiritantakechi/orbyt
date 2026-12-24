# Spec Delta

## MODIFIED Requirements

### Requirement: Fall back to upstream DNS without the proxy
When the proxy's DNS listener is unavailable, or answers that it cannot resolve a name, dnsmasq SHALL resolve with the upstream DNS obtained on WAN, at the client's first query, so the LAN is neither cut off nor made to wait for its clients' timeouts.

#### Scenario: Resolve after the proxy stops
- **WHEN** a LAN client queries an external domain, once, after the backend is stopped
- **THEN** it still gets a result

#### Scenario: Resolve while the proxy's servers refuse
- **WHEN** the backend runs with a DNS server that nothing listens on, and a LAN client queries an external domain, once
- **THEN** it gets a result
