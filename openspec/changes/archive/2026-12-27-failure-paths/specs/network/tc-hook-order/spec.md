# Spec Delta

## MODIFIED Requirements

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
