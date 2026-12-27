# network/tc-hook-order Specification

## Purpose
Define deterministic eBPF `tcx`/`clsact` attachment ordering, non-terminating pass-through verdicts, and conflict-free packet-mark bit allocations across `einat`, `qosify`, and `honk` so coexisting datapath programs never shadow or short-circuit one another.

## Requirements

### Requirement: Programs and order on the WAN port
On both WAN ingress and egress, `einat` SHALL execute first as a `tcx` link, followed by `qosify`'s classifier and (when `honk` is the active proxy) `honk`'s WAN program in either relative order as `tcx` links. Whenever `qosify` performs ingress `ifb` redirection—or runs without `tcx` support—that `qosify` program SHALL attach as a `clsact` filter executing after all `tcx` programs. No other `tc` or `tcx` programs MUST attach to WAN.

#### Scenario: Check the WAN port
- **WHEN** attached eBPF programs and `tc` filters on `pppoe-wan` are inspected while the proxy runs under either backend
- **THEN** `tcx` ingress and egress both run `einat` first followed by `qosify` (and `honk` when active), with zero legacy `clsact` filters attached

#### Scenario: The ingress shaped
- **WHEN** WAN ingress shaping is enabled while the proxy runs under either backend
- **THEN** `tcx` ingress runs `einat` first (followed by `honk` when active), `qosify`'s redirecting ingress classifier runs afterward on `clsact`, and `tcx` egress remains unchanged

#### Scenario: Kernel without tcx
- **WHEN** `qosify` is forced off `tcx` (`defaults.tcx=0`, emulating a kernel refusing `tcx` links) and WAN hooks are inspected
- **THEN** both directions run `einat`'s `tcx` program first (then `honk` when active), followed by `qosify` on `clsact`, with `qosify` classification remaining functional

### Requirement: Pass-through returns continue the chain
Every program attached to a shared `tcx`/`tc` hook MUST return `TCX_NEXT` (`TC_ACT_UNSPEC` pass-through continuation) rather than a terminating `TC_ACT_OK` verdict whenever passing a packet along, terminating the chain solely on intentional drops or redirects.

#### Scenario: ICMP reply on WAN ingress
- **WHEN** a LAN host pings an external IP and the echo reply arrives on WAN
- **THEN** `einat` reverse-translates the destination IP first, `qosify` subsequently classifies and increments its ingress counter, and the reply reaches the LAN host

#### Scenario: Fragmented UDP reply
- **WHEN** a fragmented external UDP response arrives over WAN for a LAN socket
- **THEN** every fragment is reverse-translated and delivered so the LAN application reassembles the full payload

#### Scenario: The router's direct traffic on WAN egress
- **WHEN** the proxy runs with its WAN egress hook ordered ahead of `qosify` and the router sends packets matching a `direct` rule
- **THEN** `qosify`'s egress classifier still executes on every router-originated packet before transmission

### Requirement: Only the proxy on the LAN port
On proxy-bound LAN-side interfaces, zero `tc` or `tcx` programs other than the active proxy backend's own hooks SHALL attach (`honk`'s LAN programs when `honk` is active; none when `sing-box` is active).

#### Scenario: Check the LAN port
- **WHEN** eBPF programs attached to `br-lan` are inspected under each proxy backend
- **THEN** only `honk`'s programs appear under `honk` and zero `tc`/`tcx` programs appear under `sing-box`

### Requirement: Order independent of startup order
The required WAN and LAN hook ordering SHALL hold invariantly across arbitrary daemon startup orders, individual service restarts, and PPPoE WAN redials.

#### Scenario: After restarting components
- **WHEN** `qosify`, `einat`, and the proxy backend restart sequentially and PPPoE subsequently redials
- **THEN** WAN and LAN hook attachments satisfy the ordering invariants after every step

### Requirement: Centralized mark bit allocation
All `skb->mark` / `ct mark` bits used across firmware components SHALL be declared in `config/marks.tsv` with mutually disjoint bitmasks. Static code checks MUST fail whenever any configuration uses an unregistered or overlapping packet-mark bit.

#### Scenario: Overlapping mark configured
- **WHEN** a component configuration claims a packet-mark bit already allocated to another component in `config/marks.tsv`
- **THEN** the static check fails naming both conflicting components and the overlapping bit
