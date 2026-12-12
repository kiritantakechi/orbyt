# Spec Delta

## MODIFIED Requirements

### Requirement: Built-in checks
After boot, the health check SHALL verify the following: userspace has finished starting; br-lan is up and has an address; dropbear listens on the LAN address, on a port its configuration names; uhttpd listens on the LAN address, on a port its configuration names; and every registered component check passes. WAN state MUST NOT be a criterion.

#### Scenario: WAN down, everything else healthy
- **WHEN** PPPoE cannot connect during a trial boot, and every other check is healthy
- **THEN** the health check reports success

#### Scenario: Web server not up
- **WHEN** uhttpd never listens on the LAN address within the check time limit
- **THEN** the health check reports failure

#### Scenario: Web server on ports of its configuration
- **WHEN** the web server's configuration moves it from ports 80 and 443 to others, and it listens on those and on no port 80
- **THEN** the health check reports success
