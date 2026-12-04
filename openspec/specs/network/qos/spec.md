# network/qos Specification

## Purpose
Shape the upload direction of the PPPoE WAN interface with cake and classify by DSCP; do not shape the download direction, so flowtable forwarding acceleration is preserved.

## Requirements

### Requirement: Shape upload only
With the image's configuration, egress on pppoe-wan SHALL be shaped by cake at the configured upload bandwidth, compensating for PPPoE encapsulation overhead. Ingress MUST NOT be shaped, and no ifb device SHALL exist: qosify learns DNS names without one.

#### Scenario: Inspect queueing disciplines
- **WHEN** the queueing disciplines of pppoe-wan and the network devices on the system are inspected
- **THEN** the root qdisc of pppoe-wan is cake running at the configured bandwidth, and there is no ifb device

### Requirement: Fair sharing across internal hosts
Even though address translation is done by einat, cake SHALL still share upload bandwidth fairly among LAN hosts.

#### Scenario: Two hosts upload at full speed
- **WHEN** two LAN hosts upload at the same time as fast as they can, for 60 seconds
- **THEN** their average upload rates differ by no more than 20%

### Requirement: DSCP classification
qosify SHALL classify egress traffic into the diffserv4 tins by rule (port, DNS name, bulk-flow detection).

#### Scenario: Classify into the voice tin
- **WHEN** a flow matches a rule set to the voice class
- **THEN** cake's statistics show that the flow entered the voice tin

#### Scenario: Classify by DNS name
- **WHEN** a rule sets a DNS name pattern to the voice class, a LAN host resolves a matching name through the router, and then sends a flow to the address it got
- **THEN** cake's statistics show that the flow entered the voice tin

### Requirement: Recovery after redial
After a PPPoE redial or a re-created WAN interface, shaping and classification SHALL recover within 60 seconds.

#### Scenario: PPPoE redial
- **WHEN** PPPoE disconnects and then redials successfully
- **THEN** within 60 seconds, cake and the qosify classifier reappear on pppoe-wan

### Requirement: Ingress shaping when configured
When qosify's configuration enables the ingress direction of an interface, qosify SHALL shape that interface's ingress with cake on an ifb device, to which its ingress classifier redirects the traffic. The ifb device's name SHALL be derived from the interface's device name alone, SHALL fit the kernel's limit on interface names whatever that name's length, and SHALL be what qosify's status reports for the interface. When the configuration no longer enables it, the ifb device SHALL go away.

#### Scenario: Enable ingress shaping
- **WHEN** ingress shaping is enabled for the WAN interface with a download bandwidth, a LAN host downloads, and the configuration is then restored
- **THEN** while it is enabled, cake on the interface's ifb counts the download's packets, and after the restore no ifb device remains

#### Scenario: Ingress shaping on a device with a long name
- **WHEN** ingress shaping is enabled for a device whose name is 14 characters long, and its configuration is then removed
- **THEN** qosify's status names the device's ifb, an ifb of that name exists with cake on it, its name begins with the device name's first two characters and ends with its last nine, and after the removal no ifb device remains

### Requirement: Configured whenever the daemon comes up
qosify's daemon SHALL be given the configuration each time it comes up, without waiting for a configuration change: when the system boots, when qosify is started, and when it is started again after it exits. Until the daemon is up, no boot script waits for it. A query of the service's state SHALL leave the daemon's configuration alone.

#### Scenario: A boot with no configuration change
- **WHEN** the router boots with its configuration and nothing changes it after the boot
- **THEN** pppoe-wan is shaped by cake at the configured upload bandwidth once the daemon is up

#### Scenario: The daemon exits and comes back
- **WHEN** qosify's daemon is killed and the system starts it again
- **THEN** pppoe-wan is shaped by cake at the configured upload bandwidth again, within the recovery time

#### Scenario: A status query
- **WHEN** the service's state is queried, by its init script's `running` action and by rpcd's list of the services
- **THEN** the daemon is not sent its configuration

### Requirement: QoS in the web interface
The web interface SHALL show qosify's state and its classes' counters and offer its configuration, and SHALL draw each traffic class in a color of its own, in light and in dark.

#### Scenario: The QoS page
- **WHEN** a logged-in administrator opens the QoS page while the WAN is shaped
- **THEN** the page's sources report the WAN's egress shaped by cake, as the status command does

#### Scenario: Classes told apart
- **WHEN** the colors the image's theme gives the QoS page's classes are compared, in light and in dark
- **THEN** no two classes share a color
