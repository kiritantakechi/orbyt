# network/tc-hook-order Specification

## Purpose
Define the attach order and return-value constraints for multiple eBPF/tc programs on the same interface, and how the packet mark bits used by each component are allocated, so the programs neither cut each other off nor conflict with each other.

## Requirements

### Requirement: Programs and order on the WAN port
On ingress and egress of the WAN interface, einat's program SHALL run first, then qosify's classifier and, while honk runs the proxy, honk's WAN program, in either order, all as tcx links. A classifier of qosify's that redirects, as on an ingress it shapes, SHALL be a `clsact` filter, which runs after every tcx program, and so SHALL both on a kernel that refuses tcx links. Nothing else MUST attach a tc or tcx program to the WAN interface.

#### Scenario: Check the WAN port
- **WHEN** all BPF programs and tc filters attached to pppoe-wan are inspected while the proxy runs, on either backend
- **THEN** tcx ingress and egress each hold einat's program first, then qosify's classifier and, with honk, its WAN program in either order, and no legacy tc filter is attached

#### Scenario: The ingress shaped
- **WHEN** ingress shaping is enabled for the WAN interface while the proxy runs, on either backend, and the WAN port is inspected
- **THEN** tcx ingress holds einat's program first, then honk's when it runs the proxy, and qosify's ingress classifier runs on `clsact` after them, while tcx egress is as without shaping

#### Scenario: Kernel without tcx
- **WHEN** qosify cannot use tcx links (qosify's `defaults` option `tcx` set to 0 stands in for such a kernel) and the WAN port is inspected
- **THEN** each direction runs einat's tcx program first, then honk's when it runs the proxy, and qosify's classifier on `clsact` after them, and qosify still classifies traffic

### Requirement: Pass-through returns continue the chain
When a program attached to a shared hook passes a packet, it MUST return "continue to the next program", not a terminating verdict. The only exception is when it intentionally drops or redirects the packet.

#### Scenario: ICMP reply on WAN ingress
- **WHEN** a LAN host pings an external address and the reply enters from WAN
- **THEN** the reply is first reverse-translated by einat to the internal address, then classified by qosify (qosify's ingress counters increase), and finally delivered to the host

#### Scenario: Fragmented UDP reply
- **WHEN** a LAN host receives a fragmented UDP reply that enters through WAN
- **THEN** all fragments are reverse-translated and delivered, and the application receives the complete data

#### Scenario: The router's direct traffic on WAN egress
- **WHEN** the proxy runs, any WAN program of its backend before qosify's classifier on egress, and the router sends to a target the rules classify as direct
- **THEN** qosify's egress classifier runs for each of the router's packets, and the target receives them

### Requirement: Only the proxy on the LAN port
On the LAN-side interfaces the proxy binds, no tc or tcx program but the backend's SHALL be attached: honk's while it runs the proxy, and none with sing-box.

#### Scenario: Check the LAN port
- **WHEN** all BPF programs attached to br-lan are inspected while the proxy runs, on either backend
- **THEN** only the backend's programs are present, none with sing-box

### Requirement: Order independent of startup order
The order above SHALL hold under any startup order, after any component restart, and after a PPPoE redial.

#### Scenario: After restarting components
- **WHEN** qosify, einat, and the proxy are restarted in turn, and then PPPoE redials once
- **THEN** after each step, the programs and order on the WAN and LAN ports still meet the requirements above

### Requirement: Centralized mark bit allocation
The packet mark bits used by each component SHALL be registered in a single allocation table in the repository, and the bits used by any two components MUST NOT overlap. The build check SHALL fail when the config contains an unregistered or overlapping mark.

#### Scenario: Overlapping mark configured
- **WHEN** a component's config uses a mark bit already registered by another component
- **THEN** the build check fails and reports the two conflicting components and the bit involved
