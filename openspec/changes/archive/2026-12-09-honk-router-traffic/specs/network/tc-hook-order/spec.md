# Spec Delta

## MODIFIED Requirements

### Requirement: Programs and order on the WAN port
On both ingress and egress of the WAN interface, einat's program SHALL run first, and qosify's classifier and, while honk runs, honk's WAN program after it, in either order, all attached as tcx links. Components other than these three MUST NOT attach tc or tcx programs to the WAN interface, and no legacy tc filter SHALL be attached to it. On a kernel that refuses tcx links, qosify SHALL attach its classifiers with `clsact` instead, which runs after every tcx program.

#### Scenario: Check the WAN port
- **WHEN** all BPF programs and tc filters attached to pppoe-wan are inspected while honk runs
- **THEN** tcx ingress and egress each hold einat's program first, then qosify's classifier and honk's WAN program in either order, and no legacy tc filter is attached

#### Scenario: Kernel without tcx
- **WHEN** qosify cannot use tcx links (qosify's `defaults` option `tcx` set to 0 stands in for such a kernel) and the WAN port is inspected
- **THEN** each direction runs einat's tcx program first, then honk's, and qosify's classifier on `clsact` after them, and qosify still classifies traffic

### Requirement: Pass-through returns continue the chain
When a program attached to a shared hook passes a packet, it MUST return "continue to the next program", not a terminating verdict. The only exception is when it intentionally drops or redirects the packet.

#### Scenario: ICMP reply on WAN ingress
- **WHEN** a LAN host pings an external address and the reply enters from WAN
- **THEN** the reply is first reverse-translated by einat to the internal address, then classified by qosify (qosify's ingress counters increase), and finally delivered to the host

#### Scenario: Fragmented UDP reply
- **WHEN** a LAN host receives a fragmented UDP reply that enters through WAN
- **THEN** all fragments are reverse-translated and delivered, and the application receives the complete data

#### Scenario: The router's direct traffic on WAN egress
- **WHEN** honk runs, its WAN program before qosify's classifier on egress, and the router sends to a target the rules classify as direct
- **THEN** qosify's egress classifier runs for each of the router's packets, and the target receives them
