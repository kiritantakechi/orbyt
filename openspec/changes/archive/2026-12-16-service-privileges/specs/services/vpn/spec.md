# Spec Delta

## ADDED Requirements

### Requirement: tailscaled with a VPN's capabilities alone
The router SHALL run tailscaled as root with the network's administration, raw sockets and binding low ports as its only capabilities, effective, permitted and bounding alike, and SHALL keep it from gaining another through a program it runs (no_new_privs).

#### Scenario: Inspect tailscaled's privileges
- **WHEN** the router is logged in to the tailnet with its LAN advertised
- **THEN** tailscaled runs as root with CAP_NET_ADMIN, CAP_NET_RAW and CAP_NET_BIND_SERVICE alone in its effective, permitted and bounding sets, and has no_new_privs set
