# services/traffic-accounting Specification

## Purpose
Define per-LAN-host IPv4 and IPv6 traffic accounting (`nlbwmon`): accurate byte attribution across kernel-forwarded, flowtable-offloaded, NAT-translated, and `sing-box`-proxied flows without cross-device misattribution, hourly persistence across reboots and A/B upgrades, automatic crash supervision, and localized LuCI reporting.

## Requirements

### Requirement: Each LAN device's forwarded traffic counted
The router SHALL account sent and received bytes per LAN-subnet host across all kernel-forwarded IPv4 and IPv6 connections—including software-flowtable-offloaded and `einat`-translated flows, whether or not the transparent proxy is active—attributing each connection once to its originating LAN endpoint regardless of concurrent connection volume.

#### Scenario: A download over IPv4
- **WHEN** a LAN host downloads a payload of known size over IPv4 and traffic counters are queried
- **THEN** that host's IPv4 received-byte counter increases by the payload size (plus at most packet framing/header overhead)

#### Scenario: A download over IPv6
- **WHEN** a LAN host downloads a payload of known size over IPv6 and traffic counters are queried
- **THEN** that host's IPv6 received-byte counter increases by the payload size (plus at most packet framing/header overhead)

#### Scenario: An upload
- **WHEN** a LAN host uploads a payload of known size to an external host and traffic counters are queried
- **THEN** that host's sent-byte counter increases by the payload size (plus at most packet framing/header overhead)

#### Scenario: Many connections at once
- **WHEN** a LAN host opens hundreds of concurrent IPv4 and IPv6 connections transferring known byte volumes and counters are queried
- **THEN** the host's IPv4 and IPv6 byte totals reflect the combined packet bytes across all concurrent connections

### Requirement: What the proxy takes counted for no other device
Connections proxied through `sing-box` SHALL be counted once against the originating LAN client. Connections intercepted in eBPF by `honk` bypass `conntrack` accounting and remain uncounted (making recorded totals a lower bound while `honk` runs). Under neither backend MUST proxied bytes ever be misattributed to another LAN host or to the router itself; accounting SHALL track strictly configured LAN subnets.

#### Scenario: A download through sing-box
- **WHEN** a LAN host downloads a known-size payload over a `sing-box`-proxied connection and counters are read
- **THEN** solely that LAN host's received-byte counter grows by the payload size (within packet-header bounds) and tracked subnets remain restricted to the LAN

#### Scenario: A download through honk
- **WHEN** a LAN host downloads a known-size payload over a `honk`-proxied connection and accounting flushes its counters
- **THEN** zero host entries grow by the proxied payload size and tracked subnets remain restricted strictly to the LAN

### Requirement: Counts kept through restarts and upgrades
Traffic accounting databases SHALL persist on the active slot's writable overlay, flushing automatically every hour and on clean daemon shutdown (bounding power-loss data loss to at most one hour) while surviving daemon restarts, router reboots, and config-preserving A/B firmware upgrades.

#### Scenario: After a restart of the router
- **WHEN** LAN host traffic is recorded and the router reboots cleanly
- **THEN** post-reboot accounting totals retain the pre-reboot byte counts

#### Scenario: On the upgrade's list
- **WHEN** persisted accounting files exist and `sysupgrade` backup paths plus commit intervals are inspected
- **THEN** the accounting database directory is included in preserved upgrade files and configured for hourly writes

### Requirement: Accounting resumes after its daemon ends
Unexpected termination of the accounting daemon SHALL trigger automatic `procd` respawn without manual intervention, resuming from its last persisted database checkpoint.

#### Scenario: The daemon killed
- **WHEN** the traffic-accounting daemon is terminated with `SIGKILL`
- **THEN** `procd` respawns the daemon restoring its last flushed counters and continues accounting subsequent LAN traffic

### Requirement: The counts in the web interface
LuCI SHALL provide a per-device traffic-accounting view localized into Simplified Chinese (`zh-cn`) when selected by the browser/UI language.

#### Scenario: The pages and their data
- **WHEN** an authenticated administrator opens the LuCI traffic-accounting view after LAN traffic has been recorded
- **THEN** the view renders cleanly and exposes the recorded per-device byte counters
