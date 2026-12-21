# Spec Delta

## MODIFIED Requirements

### Requirement: Sync through the proxy
The router SHALL download release artifacts to `/mnt/data/repo` with its own traffic, which the proxy routes according to rules as it routes the LAN's, so the sync does not depend on whether the router can reach GitHub directly. The download SHALL run on the router itself, in no container.

#### Scenario: Router cannot reach GitHub directly
- **WHEN** direct connections from the router to the Releases service are blocked and a sync is triggered
- **THEN** the sync still completes successfully
