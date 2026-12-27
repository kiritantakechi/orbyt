# Spec Delta

## MODIFIED Requirements

### Requirement: Built-in checks
After boot, the health check SHALL pass only while:
- userspace has started, and the settings are kept on a disk, not in memory;
- the LAN is up with an address;
- the firewall's ruleset is loaded;
- DNS, SSH and the web interface listen on the LAN address, on a port their configuration names;
- every registered component check passes.

What an administrator turned off MUST NOT fail it, and WAN state MUST NOT be a criterion.

#### Scenario: WAN down, everything else healthy
- **WHEN** PPPoE cannot connect during a trial boot, and every other check is healthy
- **THEN** the health check reports success

#### Scenario: The proxy on without a WAN
- **WHEN** the router has no WAN, and the proxy is on with a rule for a list that was never fetched
- **THEN** the health check reports success

#### Scenario: Web server not up
- **WHEN** uhttpd never listens on the LAN address within the check time limit
- **THEN** the health check reports failure

#### Scenario: Web server on ports of its configuration
- **WHEN** the web server's configuration moves it from ports 80 and 443 to others, and it listens on those and on no port 80
- **THEN** the health check reports success

#### Scenario: DNS server not up
- **WHEN** dnsmasq never listens on the LAN address within the check time limit
- **THEN** the health check reports a failure that names DNS

#### Scenario: Firewall not loaded
- **WHEN** the firewall starts at boot, and its ruleset is not loaded within the check time limit
- **THEN** the health check reports a failure that names the firewall

#### Scenario: Settings kept in memory
- **WHEN** the system runs with an overlay in memory, as it does when the one on its disk cannot be mounted, or cannot become the root
- **THEN** the health check reports a failure that names the overlay

#### Scenario: Services turned off
- **WHEN** an administrator has kept dnsmasq from starting at boot and turned the web interface off in its configuration, and neither runs
- **THEN** the health check reports success

### Requirement: Slot status query
An administrator SHALL be able to run one command to see the current slot, whether it is confirmed, the result of the most recent health check, and the failed checks. When the current slot runs because the one the bootloader tries first did not boot, the command and the system log SHALL say so and name that slot. The U-Boot environment SHALL stay as it is, so that the next start tries that slot again.

#### Scenario: Query status
- **WHEN** an administrator runs the slot status command
- **THEN** the output shows the current slot (a or b), whether it is confirmed, and the time and result of the most recent check, plus the failed checks on failure

#### Scenario: The slot tried first did not boot
- **WHEN** the U-Boot environment names one slot, confirmed, the other one runs, and the health check passes
- **THEN** the slot status command, the web interface and the system log say that the slot the environment names did not boot, and the environment still names it
