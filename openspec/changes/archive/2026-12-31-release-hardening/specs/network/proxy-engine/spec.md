# Spec Delta

## MODIFIED Requirements

### Requirement: Subscriptions fetched when due
`cron` SHALL invoke `orbyt-proxy` updates hourly, and `netifd` SHALL invoke one each time the WAN comes up, so a router configured without a WAN gets its nodes as soon as it has one. Each update run SHALL re-fetch a subscription only once its configured refresh interval (defaulting to 24 hours) has elapsed since its last successful fetch, re-render the active backend configuration from cached subscriptions, and trigger a backend service reload even when rendered output is unchanged.

#### Scenario: An update within the interval
- **WHEN** `orbyt-proxy` runs two scheduled updates inside a subscription's refresh interval
- **THEN** the remote URL is fetched only once, and `root`'s crontab schedules hourly update runs

#### Scenario: An update after a reload that did not come
- **WHEN** a new backend configuration was previously written without notifying the running backend process and `orbyt-proxy` runs an update
- **THEN** the update reloads the backend service onto the newly rendered configuration

#### Scenario: The WAN comes up
- **WHEN** a subscription has not been fetched yet and the router's WAN session is established anew
- **THEN** `orbyt-proxy` fetches the subscription without waiting for the hourly run, and proxied traffic egresses through the fetched node
