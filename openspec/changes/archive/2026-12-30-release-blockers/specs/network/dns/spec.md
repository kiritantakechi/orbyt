# Spec Delta

## MODIFIED Requirements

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
