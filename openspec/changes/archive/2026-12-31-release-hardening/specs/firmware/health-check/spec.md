# Spec Delta

## MODIFIED Requirements

### Requirement: Built-in checks
Post-boot health checks SHALL pass only while:
- userspace is running with settings on a persistent disk overlay rather than `tmpfs`;
- the LAN interface is up with an IP address;
- the `fw4` ruleset, not its fallback, is loaded;
- enabled DNS, SSH, and web services listen on the LAN address at their configured ports;
- every registered component check passes.

Administrator-disabled services MUST NOT fail the check, and WAN state MUST NOT be required.

#### Scenario: WAN down, everything else healthy
- **WHEN** PPPoE fails to establish a WAN session during a trial boot while all local checks pass
- **THEN** the health check succeeds and confirms the slot

#### Scenario: The proxy on without a WAN
- **WHEN** the router has no WAN link while the transparent proxy is enabled with an unfetched remote rule list
- **THEN** the health check succeeds

#### Scenario: Web server not up
- **WHEN** `uhttpd` fails to bind the LAN address within the health-check timeout
- **THEN** the health check reports failure

#### Scenario: Web server on ports of its configuration
- **WHEN** `uhttpd` is configured on custom non-default ports instead of `80`/`443` and listens on those configured ports
- **THEN** the health check succeeds

#### Scenario: DNS server not up
- **WHEN** `dnsmasq` fails to bind the LAN address within the health-check timeout
- **THEN** the health check fails and names DNS in the failed-checks list

#### Scenario: Firewall not loaded
- **WHEN** `fw4` is enabled at boot but fails to load its nftables ruleset within the timeout
- **THEN** the health check fails and names the firewall in the failed-checks list

#### Scenario: Settings kept in memory
- **WHEN** the system falls back to a volatile `tmpfs` RAM overlay because the persistent disk overlay failed to mount
- **THEN** the health check fails and names the persistent overlay check

#### Scenario: Services turned off
- **WHEN** an administrator disables both `dnsmasq` boot startup and the web server in UCI configuration so neither listens
- **THEN** the health check skips those disabled services and reports success

#### Scenario: Firewall on its fallback
- **WHEN** nftables refuses the configured ruleset at the firewall's start and `fw4` loads its fallback
- **THEN** the health check fails and names the firewall in the failed-checks list
