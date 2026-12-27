# services/dynamic-dns Specification

## Purpose
Define event-driven Cloudflare Dynamic DNS (`ddns`) updates for WAN IPv4 and global IPv6 addresses, empty factory defaults, strict API token confidentiality, non-disruptive configuration reloads, and LuCI status integration.

## Requirements

### Requirement: The WAN's addresses in DNS
For each enabled DDNS service instance, the router SHALL maintain the configured Cloudflare DNS record pointing at the active WAN address—updating `A` records with the WAN IPv4 address and `AAAA` records with the WAN global IPv6 address.

#### Scenario: Records after dialing in
- **WHEN** WAN connects with both IPv4 and IPv6 Cloudflare DDNS instances enabled
- **THEN** Cloudflare's `A` record matches the WAN IPv4 address, its `AAAA` record matches the WAN global IPv6 address, and both updater daemons remain running

### Requirement: No dynamic DNS until configured
Firmware images SHALL ship with zero preconfigured DDNS entries, stripping all sample sections bundled by upstream `ddns-scripts`.

#### Scenario: A fresh install
- **WHEN** a freshly flashed router boots
- **THEN** `/etc/config/ddns` contains zero configured DDNS service instances

### Requirement: Updates when the address changes
DDNS instances SHALL update Cloudflare immediately upon WAN `ifup` or WAN IP change—without waiting for periodic polling intervals, even if hotplug delivers `ifup` without a preceding `ifdown`. Current record state SHALL be queried directly from Cloudflare's REST API rather than cached DNS lookups, skipping write calls whenever the record already matches the active WAN IP.

#### Scenario: A new address after a redial
- **WHEN** PPPoE disconnects and redials onto a new WAN IPv4 address
- **THEN** Cloudflare's `A` record updates to the new IPv4 address within 2 minutes of `ifup` (ahead of periodic timers) while the IPv6 updater continues running

#### Scenario: An ifup with no ifdown before it
- **WHEN** a WAN `ifup` hotplug event fires without a prior `ifdown` while the IPv4 updater is sleeping between checks and Cloudflare holds a stale IP
- **THEN** Cloudflare's `A` record updates within 2 minutes without disturbing the running IPv6 updater

#### Scenario: A record already current
- **WHEN** a DDNS updater starts while Cloudflare's API already holds the router's current WAN IP
- **THEN** the updater verifies the current record via Cloudflare's API and performs zero DNS record writes

### Requirement: The API token kept secret
Firmware images MUST NOT include any Cloudflare API token. On a configured router, files storing the token SHALL have root-only permissions, and the token MUST NOT appear in process command-line arguments (`argv`), syslog, or per-service DDNS log files at any verbosity level.

#### Scenario: Readable by root alone
- **WHEN** a Cloudflare DDNS service is configured with an API token
- **THEN** on-disk files containing the token are owned and readable solely by `root`

#### Scenario: No process's arguments
- **WHEN** a DDNS instance executes an authenticated record update against Cloudflare
- **THEN** zero spawned processes expose the API token in `argv` at any point while HTTPS API requests authenticate normally

#### Scenario: Not in the logs
- **WHEN** a DDNS update runs at maximum debug logging verbosity
- **THEN** neither syslog nor `/var/log/ddns/*` contains the Cloudflare API token

### Requirement: A changed configuration takes effect
Applying DDNS UCI changes via standard service reload (as triggered by LuCI save-and-apply or `config-push`) SHALL take effect immediately so running DDNS instances adopt updated settings and credentials without requiring a manual restart.

#### Scenario: A new token
- **WHEN** an active DDNS instance's API token is updated and the DDNS service reloads
- **THEN** subsequent Cloudflare API requests immediately authenticate with the updated token

### Requirement: Dynamic DNS in the web interface
LuCI SHALL expose DDNS configuration and per-service synchronization state under the `Services` menu, complete with Simplified Chinese (`zh-cn`) translations.

#### Scenario: The services' state
- **WHEN** the LuCI DDNS status backend queries configured DDNS instances
- **THEN** every configured instance is returned (showing the current registered IP for enabled instances) and the view appears under `Services` with Simplified Chinese strings
