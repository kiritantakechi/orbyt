# services/containers Specification

## Purpose
Define rootful Podman application container hosting on the external data disk: `containers`-subvolume storage isolation, unified `fw4`/`einat` firewall and NAT integration, transparent-proxy routing, declarative boot-time Pod reconciliation, LAN/VPN reachability, and read-only LuCI management.

## Requirements

### Requirement: Containers stored on the data disk
All container image layers, volumes, and persistent runtime state SHALL reside exclusively on the data disk's `containers` subvolume; zero container layers or container data MUST ever be written to the internal boot disk.

#### Scenario: Pull an image
- **WHEN** Podman pulls a container image on the router
- **THEN** image layers are stored under the `containers` subvolume and root `/overlay` disk usage does not grow

### Requirement: Runtime commands that start at the same time
Concurrent Podman CLI invocations—including simultaneous startups right after boot before volatile `/tmp`/`/run` runtime directories exist—SHALL all initialize and agree on the persistent storage configuration recorded on `containers`, and SHALL leave zero lingering sub-mounts under `containers` once all commands exit regardless of execution interleaving.

#### Scenario: Runtime commands at the same time
- **WHEN** multiple `podman` commands launch simultaneously across repeated runs starting with uninitialized volatile RAM runtime directories
- **THEN** every invocation succeeds without storage-config mismatch errors and zero residual mounts remain beneath `containers` afterward

### Requirement: Single firewall and single NAT
Podman MUST NOT install standalone `nftables`/`iptables` firewall or NAT tables. Instead, `podman0` SHALL belong to a dedicated `fw4` firewall zone, outbound IPv4 container traffic SHALL undergo `einat` full-cone NAT alongside LAN traffic (falling back to `fw4` masquerade when `einat` is inactive), and inbound WAN port forwards SHALL be configured strictly through `fw4`.

#### Scenario: Check the ruleset
- **WHEN** a bridged container is running and `nft list ruleset` is inspected
- **THEN** zero Podman/netavark firewall tables exist—only `fw4` and Orbyt datapath tables appear

#### Scenario: Container reaches the internet
- **WHEN** a bridged container opens an outbound internet connection
- **THEN** the connection succeeds and the remote server observes the router's WAN IP address

#### Scenario: Expose a container port
- **WHEN** an `fw4` WAN port-forward rule (outside `einat`'s NAT port pool) targets a running container's IP and port
- **THEN** external hosts on WAN reach the exposed container service

### Requirement: Containers behind the transparent proxy
Traffic traversing `podman0` SHALL be split by transparent-proxy routing rules identically to LAN traffic under either proxy backend, no rule SHALL open a private address or the router to a container that the firewall keeps from it, and proxy startups and restarts MUST leave Podman's registered container network-namespace mounts undisturbed.

#### Scenario: Container reaches a proxied target
- **WHEN** a running container connects to an external address matched by a proxy rule
- **THEN** the flow egresses through the configured upstream proxy node

#### Scenario: The proxy restarts beside the Pods
- **WHEN** the active proxy backend restarts while Pods (started either before or during proxy execution) are running
- **THEN** Podman's registered netns bind mounts remain intact

#### Scenario: A container names a direct domain to a private address
- **WHEN** a rule sends a domain `direct` and a container requests that domain at a LAN host's address and at each address of the router
- **THEN** no request is answered, while the same request at an internet address is

### Requirement: Containers declared on the data disk and started on boot
Application Pods SHALL be defined by declarative YAML manifests stored on the data disk. Once the data disk mounts, the reconciliation service SHALL start declared Pods idempotently (skipping rebuilds when declarations are unchanged). Any Pod failing to start (such as an unreachable image pull) MUST NOT block sibling Pods; the service SHALL report failed declarations and continue retrying them in the background while the disk stays mounted.

#### Scenario: Start on boot
- **WHEN** the data disk holds a valid Pod declaration (such as qBittorrent) across a router reboot
- **THEN** the Pod starts automatically once the data disk mounts

#### Scenario: Declaration unchanged
- **WHEN** Pod reconciliation is re-triggered without modifying an active Pod's declaration file
- **THEN** the running Pod continues uninterrupted without recreation

#### Scenario: A declaration that cannot start
- **WHEN** two Pod declarations exist and the lexically first declaration references an unavailable container image
- **THEN** the second Pod still starts cleanly while the reconciliation command exits nonzero naming the failed first declaration

#### Scenario: An image that comes later
- **WHEN** a Pod's container image is temporarily unreachable at mount time and becomes reachable later
- **THEN** background retry pulls the image and starts that Pod automatically without disturbing already-running Pods

### Requirement: A Pod replaced once its images are there
When a running Pod's declaration changes, the existing Pod SHALL continue running until every image required by the updated declaration is pulled onto the data disk—keeping the old Pod running if any pull fails. Partially created Pods from failed plays SHALL be torn down and recreated cleanly on the next reconciliation rather than mistaken for healthy deployments, and Pods whose declarations are deleted SHALL be stopped and removed.

#### Scenario: A Pod pushed beside a running one
- **WHEN** `config-push` deploys a second Pod declaration and a later push removes that second declaration
- **THEN** the second Pod starts on the first push and is removed on the second push while the first Pod runs uninterrupted throughout

#### Scenario: A new image that cannot be had
- **WHEN** a running Pod's declaration updates to reference an unavailable container image
- **THEN** the existing Pod continues running on its prior image while reconciliation reports failure naming the Pod

#### Scenario: A Pod half made
- **WHEN** an updated Pod declaration pulls its images, fails mid-creation during `kube play`, and is then reverted to its prior working declaration
- **THEN** reconciliation tears down the incomplete Pod and recreates the working Pod cleanly

### Requirement: A container restarted after the service that started it ended
Individual containers and Pods SHALL stop and start cleanly—retaining working internal container-bridge DNS resolution—even after the boot/mount reconciliation job that originally launched them has exited.

#### Scenario: The Pods' service ended
- **WHEN** the Pod startup service finishes launching Pods and exits, and an application container is subsequently stopped and started manually
- **THEN** both stop and start succeed and internal container DNS continues answering queries from the restarted container

### Requirement: Containers stopped with their service
Stopping the container management service SHALL terminate all running and mid-startup containers completely, leaving clean runtime state so a subsequent service start launches every declared Pod without errors.

#### Scenario: Stopped as it starts the containers
- **WHEN** the container service is stopped mid-reconciliation while Pods are still starting, and is started again afterward
- **THEN** zero containers remain running after `stop`, and all declared Pods start cleanly on the subsequent `start`

### Requirement: App containers stay out of the firmware
User applications such as qBittorrent SHALL run exclusively as data-disk containers; shipped firmware images MUST NOT bundle their native OpenWrt packages or heavy GUI/runtime libraries.

#### Scenario: Check the image
- **WHEN** packages installed in the built rootfs image are listed
- **THEN** `qbittorrent`, Qt libraries, and `libtorrent` are all absent

### Requirement: The Pods in the web interface
LuCI's Containers page SHALL list every declared Pod with its running state, bridge IP address, and member containers (images and states), allowing administrators to start, stop, restart, inspect recent container logs, re-run declarative reconciliation, and view each Pod's YAML declaration read-only (mutations occur strictly via `config-push`).

#### Scenario: The containers' page
- **WHEN** an authenticated administrator opens the LuCI Containers page while a declared Pod is running
- **THEN** the page displays the running Pod, its IP address, and each member container's image and status

#### Scenario: A Pod stopped and started from the page
- **WHEN** an administrator stops a running Pod from LuCI and subsequently starts it again
- **THEN** the Pod's containers stop completely and then start back up

#### Scenario: A Pod's logs and declaration
- **WHEN** an administrator views a Pod's logs and YAML declaration in LuCI
- **THEN** recent container output and the exact on-disk YAML declaration render read-only with no edit/save controls

#### Scenario: A Pod restarted from the page
- **WHEN** an administrator clicks restart on a running Pod in LuCI
- **THEN** the Pod's containers restart onto fresh instances and resume serving traffic

#### Scenario: The declarations played again from the page
- **WHEN** a declared Pod was stopped via CLI and an administrator triggers declarative reconciliation from LuCI
- **THEN** the stopped Pod starts and resumes serving identically to data-disk mount reconciliation

### Requirement: Reached from the LAN and the VPNs
Containers on `podman0` SHALL be reachable at their container-network IPs from LAN hosts, WireGuard peers, and Tailscale peers (via an advertised `podman0` subnet route, while exit-node clients remain isolated from private router subnets), whereas containers MUST NOT be permitted to initiate outbound connections into the LAN zone.

#### Scenario: WireGuard device reaches a container
- **WHEN** a remote WireGuard peer routes the container subnet across `wg0` and connects to a running container's IP
- **THEN** the container accepts and answers the connection

#### Scenario: Tailnet device reaches a container
- **WHEN** a remote tailnet peer accepts the router's advertised container-subnet route and connects to a running container's IP
- **THEN** the container accepts and answers the connection
