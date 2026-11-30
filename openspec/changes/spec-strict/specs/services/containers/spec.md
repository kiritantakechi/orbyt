# Spec Delta

## REMOVED Requirements

### Requirement: Container storage on the data disk
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Containers stored on the data disk" and "Runtime commands that start at the same time", below, hold its text and its scenarios between them.

### Requirement: Declarative definition and autostart on boot
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Containers declared on the data disk and started on boot" and "A container restarted after a service's container ended", below, hold its text and its scenarios between them.

## ADDED Requirements

### Requirement: Containers stored on the data disk
Container images and container data SHALL all be stored on `@containers`. The boot disk MUST NOT hold any container image layers or container data.

#### Scenario: Pull an image
- **WHEN** a container image is pulled
- **THEN** the image layers are written to `@containers`, and usage of the overlay partition does not increase

### Requirement: Runtime commands that start at the same time
Container runtime commands that start at the same time SHALL all accept the storage configuration that the runtime recorded on `@containers`, however their start interleaves with the creation of the runtime's working directories. Once they have ended, nothing they mounted SHALL stay mounted under `@containers`, however their work interleaves with one another's.

#### Scenario: Runtime commands at the same time
- **WHEN** several container runtime commands start at once, repeatedly, each time with the runtime's working directories in RAM not yet created, as after a boot
- **THEN** every command succeeds, none reports a mismatch with the recorded storage configuration, and nothing stays mounted under `@containers` once they have all ended

### Requirement: Containers declared on the data disk and started on boot
App containers SHALL be defined by declaration files stored on the data disk. After the data disk is mounted, the system SHALL start the corresponding containers automatically from these declaration files, with consistent results on repeated runs (no rebuild when the declaration is unchanged). A declaration whose container cannot be started MUST NOT keep the others from starting; the start SHALL report each that failed.

#### Scenario: Start on boot
- **WHEN** the data disk holds a declaration file for an app container (for example, qBittorrent) and the system reboots
- **THEN** the container runs automatically once the data disk is mounted

#### Scenario: Declaration unchanged
- **WHEN** the declaration file is unchanged and the startup flow is triggered again
- **THEN** the running container is not rebuilt

#### Scenario: A declaration that cannot start
- **WHEN** the data disk holds two declarations, and the one that comes first by name names an image that cannot be had, and the startup flow runs
- **THEN** the other container runs, and the startup flow fails, naming the declaration that did not start

### Requirement: A container restarted after a service's container ended
A container SHALL stop and start again, its network's DNS answering it, also after a service that ran a container of its own has ended.

#### Scenario: A service's container ended
- **WHEN** a service ran a container on podman's network and ended with it, as the release sync does, and the app container is then stopped and started again
- **THEN** both succeed, and the network's DNS answers the app container
