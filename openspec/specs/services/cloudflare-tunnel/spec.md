# services/cloudflare-tunnel Specification

## Purpose
Define outbound Cloudflare Tunnel (`cloudflared`) integration: outbound-only WAN connections recovering across PPPoE redials and prolonged DNS outages, disabled factory defaults, strict token confidentiality, unprivileged capability-free execution, live configuration reloads, bounded syslog logging, and LuCI management.

## Requirements

### Requirement: A tunnel dialed out once configured
When a tunnel token is configured and enabled, the router SHALL run `cloudflared` to resolve and dial Cloudflare's edge outbound over WAN—reconnecting from the updated public IP after PPPoE redials—without opening any inbound WAN ports. Disabling the tunnel and reloading SHALL terminate the connector process.

#### Scenario: Dialed once configured
- **WHEN** a tunnel token is configured, enabled, and reloaded
- **THEN** `cloudflared` starts, dials Cloudflare's DNS-resolved edge endpoint from the router's WAN IP, and opens zero new inbound WAN listeners

#### Scenario: Dialed again after a redial
- **WHEN** WAN PPPoE redials onto a new public IPv4 address while the tunnel is enabled
- **THEN** `cloudflared` re-establishes its outbound tunnel session from the new WAN IP

#### Scenario: Disabled again
- **WHEN** an active tunnel is disabled in configuration and reloaded
- **THEN** the `cloudflared` connector stops completely

### Requirement: The connector kept started through an outage
While the tunnel is enabled, `procd` SHALL continue supervising and retrying `cloudflared` indefinitely across arbitrarily long WAN or DNS outages so the tunnel reconnects automatically once Cloudflare edge hostnames become resolvable again without manual intervention.

#### Scenario: Dialed after its names could not be resolved
- **WHEN** Cloudflare edge DNS names remain unresolvable past `procd`'s default crash-giveup window and subsequently recover
- **THEN** `cloudflared` reconnects to Cloudflare's edge automatically without a manual service restart

### Requirement: No tunnel until configured
Firmware images SHALL ship with Cloudflare Tunnel disabled and unconfigured: `cloudflared` MUST NOT start or send network traffic until an administrator configures a token and enables the service.

#### Scenario: A fresh install
- **WHEN** a freshly flashed router boots with WAN connected
- **THEN** tunnel configuration is disabled with no token, no `cloudflared` process runs, and zero connections target Cloudflare's edge

### Requirement: The tunnel token kept secret
Firmware images MUST NOT include any tunnel token. On a configured router, every file containing the tunnel token SHALL be readable strictly by `root`, and the token MUST NOT appear in process command-line arguments (`argv`), syslog, or any log file even at maximum connector log verbosity.

#### Scenario: Readable by root alone
- **WHEN** a tunnel token is configured and `cloudflared` is running
- **THEN** every file containing the token is owned and readable solely by `root`

#### Scenario: No process's arguments
- **WHEN** `cloudflared` runs authenticated with its tunnel token
- **THEN** zero running processes expose the tunnel token in `argv`

#### Scenario: Not in the logs
- **WHEN** `cloudflared` starts at its most verbose debug log level
- **THEN** neither syslog nor any file under `/var/log` contains the tunnel token

### Requirement: The connector without privileges
`cloudflared` SHALL run under a dedicated non-root user and group holding zero Linux capabilities across effective, permitted, and bounding sets, with `no_new_privs` enabled to block privilege escalation.

#### Scenario: The connector's user
- **WHEN** `/proc/<pid>/status` of a running `cloudflared` connector is inspected
- **THEN** it runs under its dedicated non-root UID/GID with empty effective, permitted, and bounding capability masks and `NoNewPrivs` set to `1`

### Requirement: A changed configuration takes effect
Reloading tunnel configuration SHALL apply updates immediately without requiring a manual stop/start: changing the tunnel token while running SHALL terminate the old connector instance and launch a new instance authenticating with the updated token.

#### Scenario: A new token
- **WHEN** the configured tunnel token is replaced and the service reloads
- **THEN** the previous `cloudflared` PID exits and a new `cloudflared` process connects using the updated token

### Requirement: The connector's log in the system log
Under default firmware configuration, `cloudflared` SHALL emit logs strictly to the bounded system log (`syslog`) and write zero standalone log files so long-running operation cannot exhaust router RAM or `/var/log`.

#### Scenario: Logged to the system log
- **WHEN** `cloudflared` starts and connects to Cloudflare's edge
- **THEN** connector log entries appear in `logread` and zero `cloudflared` files exist under `/var/log`

### Requirement: The tunnel in the web interface
LuCI SHALL provide a localized Cloudflare Tunnel page (including Simplified Chinese translations) exposing tunnel settings alongside live connector log entries read from syslog.

#### Scenario: The page and its log
- **WHEN** an authenticated administrator opens the LuCI Cloudflare Tunnel config and log views while `cloudflared` is running
- **THEN** both views render cleanly and the log tab displays `cloudflared`'s syslog output
