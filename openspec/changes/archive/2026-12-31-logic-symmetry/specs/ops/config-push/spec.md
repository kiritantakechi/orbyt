# Spec Delta

## ADDED Requirements

### Requirement: The proxy's backend switched on the router alone
`config-push` SHALL refuse a UCI template of the proxy's backend selection and name `orbyt-proxy use`, which stops one backend and starts the other. A pushed selection would do neither and leave no backend running after the next boot.

#### Scenario: A template of the proxy's selection
- **WHEN** the private repository holds `uci/orbyt-proxy.uci.tmpl` and a push runs
- **THEN** the push aborts before connecting and names the command that switches the backend

## MODIFIED Requirements

### Requirement: A push cut short undone
An interrupted apply—such as an unexpected power loss mid-service—MUST NOT leave a partially applied service configuration. On next boot, before starting services, the router SHALL roll back the interrupted service from its journal and SHALL roll back files on the data disk once it is mounted, before any Pod starts, or else at the next push.

#### Scenario: The power cut while a service changes
- **WHEN** power is cut after a push writes a lockout service configuration but before workstation confirmation completes
- **THEN** the router restores the service's pre-push configuration during early boot and comes up reachable over SSH

#### Scenario: The data disk back after the boot
- **WHEN** power is cut while a push changes the Pods, the router boots without its data disk, and the disk is mounted later
- **THEN** the Pods' previous declarations are back before any Pod starts
