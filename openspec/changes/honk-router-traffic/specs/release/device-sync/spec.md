# Spec Delta

## MODIFIED Requirements

### Requirement: Sync through the proxy
The router SHALL download release artifacts to `/mnt/data/repo` with its own traffic, which honk routes according to rules as it routes the LAN's, so the sync does not depend on whether the router can reach GitHub directly. The download SHALL run on the router itself, in no container.

#### Scenario: Router cannot reach GitHub directly
- **WHEN** direct connections from the router to the Releases service are blocked and a sync is triggered
- **THEN** the sync still completes successfully

### Requirement: The sync waits for its datapath
When the transparent proxy is enabled, the sync SHALL send its first request only once the proxy holds the WAN interface, so that no request leaves before the datapath that routes it, and SHALL fail without a request if the proxy does not hold it within 120 seconds. A request that fails in transit SHALL be retried a bounded number of times, and the sync SHALL report a release it could not download as failed, without activating anything.

#### Scenario: The sync starts before the proxy
- **WHEN** a sync starts while the transparent proxy is enabled but has not yet attached to the WAN interface
- **THEN** the sync sends no request until the proxy holds the WAN interface, and then downloads the release through the proxy
