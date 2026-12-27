# Spec Delta

## MODIFIED Requirements

### Requirement: Containers stored on the data disk
Container images and container data SHALL all be stored on the data disk's `containers` subvolume. The boot disk MUST NOT hold any container image layers or container data.

#### Scenario: Pull an image
- **WHEN** a container image is pulled
- **THEN** the image layers are written to `containers`, and usage of the overlay partition does not increase

### Requirement: Runtime commands that start at the same time
Container runtime commands that start at the same time SHALL all accept the storage configuration that the runtime recorded on `containers`, however their start interleaves with the creation of the runtime's working directories. Once they have ended, nothing they mounted SHALL stay mounted under `containers`, however their work interleaves with one another's.

#### Scenario: Runtime commands at the same time
- **WHEN** several container runtime commands start at once, repeatedly, each time with the runtime's working directories in RAM not yet created, as after a boot
- **THEN** every command succeeds, none reports a mismatch with the recorded storage configuration, and nothing stays mounted under `containers` once they have all ended

### Requirement: Containers declared on the data disk and started on boot
App containers SHALL be defined by declaration files stored on the data disk. After the data disk is mounted, the system SHALL start the corresponding containers automatically from these declaration files, with consistent results on repeated runs (no rebuild when the declaration is unchanged). A declaration whose container cannot be started MUST NOT keep the others from starting; the start SHALL report each that failed, and try it again while the disk stays mounted.

#### Scenario: Start on boot
- **WHEN** the data disk holds a declaration file for an app container (for example, qBittorrent) and the system reboots
- **THEN** the container runs automatically once the data disk is mounted

#### Scenario: Declaration unchanged
- **WHEN** the declaration file is unchanged and the startup flow is triggered again
- **THEN** the running container is not rebuilt

#### Scenario: A declaration that cannot start
- **WHEN** the data disk holds two declarations, and the one that comes first by name names an image that cannot be had, and the startup flow runs
- **THEN** the other container runs, and the startup flow fails, naming the declaration that did not start

#### Scenario: An image that comes later
- **WHEN** the image of a declaration cannot be had as the data disk is mounted, and can be later
- **THEN** its container runs without anyone's doing, and those that ran are left alone

## ADDED Requirements

### Requirement: Containers stopped with their service
Stopping the service that starts the containers SHALL leave none of them running, one it was starting included, and none that a later start fails on.

#### Scenario: Stopped as it starts the containers
- **WHEN** the service that starts the containers is stopped while the startup flow runs, and started again later
- **THEN** no container runs after the stop, and all run after the start

### Requirement: A Pod replaced once its images are there
A Pod whose declaration changed SHALL run on until the images of the new one are on the data disk, and stay when one cannot be had. A Pod that could not be made whole SHALL be made anew at the next run, never taken for the one its declaration describes. A Pod whose declaration is gone SHALL be removed.

#### Scenario: A Pod pushed beside a running one
- **WHEN** a push brings the declaration of a second Pod, and then one that takes it away
- **THEN** the second Pod runs after the first push and is gone after the second, and the first Pod's container ran through both

#### Scenario: A new image that cannot be had
- **WHEN** a running Pod's declaration changes to an image that cannot be had
- **THEN** the Pod runs on as it was, and the run fails naming it

#### Scenario: A Pod half made
- **WHEN** a Pod's new declaration has its images and still cannot be played, and the earlier declaration comes back
- **THEN** the Pod is made anew of the earlier one
