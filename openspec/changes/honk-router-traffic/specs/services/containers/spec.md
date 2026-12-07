# Spec Delta

## REMOVED Requirements

### Requirement: A container restarted after a service's container ended
**Reason**: The release sync, which its scenario named, no longer runs a container (honk-router-traffic D5); the service that starts the Pods also ends once they run.
**Migration**: "A container restarted after the service that started it ended", below, with its scenario on the Pods' own service.

## ADDED Requirements

### Requirement: A container restarted after the service that started it ended
A container SHALL stop and start again, its network's DNS answering it, also after the service that started it on podman's network has ended.

#### Scenario: The Pods' service ended
- **WHEN** the service that starts the Pods has started them and ended, and the app container is then stopped and started again
- **THEN** both succeed, and the network's DNS answers the app container
