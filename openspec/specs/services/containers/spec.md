# services/containers Specification

## Purpose
Defines where the container runtime stores data, how networking and firewalling are divided, how container traffic relates to the transparent proxy, and how declaratively defined app containers start automatically on boot.

## Requirements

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

### Requirement: Single firewall and single NAT
The container runtime MUST NOT install its own firewall or NAT rules. The container bridge SHALL belong to a dedicated zone in fw4, and outbound address translation for containers SHALL be done by einat, as for the LAN (falling back to masquerade when einat is unavailable). Exposing a container port externally SHALL be done with fw4 port forward rules.

#### Scenario: Check the ruleset
- **WHEN** a bridged container is run and the nftables ruleset is inspected
- **THEN** it contains no tables created by the container runtime, only rules from fw4 and the datapath components

#### Scenario: Container reaches the internet
- **WHEN** a bridged container accesses the internet
- **THEN** the access succeeds, and the source address seen externally is the router's WAN address

#### Scenario: Expose a container port
- **WHEN** a WAN port forward to a container is configured in fw4, with a port outside einat's port range
- **THEN** the container port is reachable from outside

### Requirement: Containers behind the transparent proxy
Traffic on the container bridge SHALL be split by the proxy according to the rules, the same as LAN traffic, whichever backend runs it. The proxy SHALL leave the containers' network namespaces where podman registered them.

#### Scenario: Container reaches a proxied target
- **WHEN** a container accesses a target that the rules send through the proxy
- **THEN** the traffic leaves through the proxy node

#### Scenario: The proxy restarts beside the Pods
- **WHEN** the proxy restarts while the Pods run, with a Pod's network namespace registered before the proxy started or while it ran
- **THEN** the namespace stays where podman registered it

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

### Requirement: A container restarted after the service that started it ended
A container SHALL stop and start again, its network's DNS answering it, also after the service that started it on podman's network has ended.

#### Scenario: The Pods' service ended
- **WHEN** the service that starts the Pods has started them and ended, and the app container is then stopped and started again
- **THEN** both succeed, and the network's DNS answers the app container

### Requirement: Containers stopped with their service
Stopping the service that starts the containers SHALL leave none of them running, one it was starting included, and none that a later start fails on.

#### Scenario: Stopped as it starts the containers
- **WHEN** the service that starts the containers is stopped while the startup flow runs, and started again later
- **THEN** no container runs after the stop, and all run after the start

### Requirement: App containers stay out of the firmware
Apps such as qBittorrent SHALL run as containers, and the firmware image MUST NOT include their native packages.

#### Scenario: Check the image
- **WHEN** the packages in the firmware image are listed
- **THEN** the list contains no qBittorrent, Qt, or libtorrent

### Requirement: The Pods in the web interface
The web interface SHALL show each declared Pod, whether it runs, its containers with their images and states, and its address. It SHALL start, stop and restart a Pod, show its containers' recent logs, and play the declarations again as their mount does. It SHALL show a Pod's declaration and MUST NOT change it: the declarations are the configuration push's.

#### Scenario: The containers' page
- **WHEN** a logged-in administrator opens the containers' page while a declared Pod runs
- **THEN** it shows the Pod running, with its containers, their images and states, and its address

#### Scenario: A Pod stopped and started from the page
- **WHEN** the administrator stops a running Pod from the page, then starts it
- **THEN** its containers stop, then run again

#### Scenario: A Pod's logs and declaration
- **WHEN** the administrator opens a Pod's logs and its declaration from the page
- **THEN** the page shows its containers' recent output and the declaration as the data disk holds it, and offers no way to change it

#### Scenario: A Pod restarted from the page
- **WHEN** the administrator restarts a running Pod from the page
- **THEN** its containers are started anew, and the Pod runs and serves again

#### Scenario: The declarations played again from the page
- **WHEN** a declared Pod was stopped outside the page, and the administrator plays the declarations again from the page
- **THEN** the Pod runs and serves again, as at the data disk's mount

### Requirement: Reached from the LAN and the VPNs
A container SHALL be reachable at its address on the container network from the LAN, from WireGuard devices and from tailnet devices (through a subnet route for that network that the router advertises; the router as their exit node keeps its own networks from them), as a LAN host is. Containers MUST NOT open connections to the LAN.

#### Scenario: WireGuard device reaches a container
- **WHEN** a WireGuard device routes a container's address through its tunnel and opens it
- **THEN** the container answers

#### Scenario: Tailnet device reaches a container
- **WHEN** a tailnet device takes the container network's subnet route through this router and opens a container's address
- **THEN** the container answers
