# Spec Delta

## MODIFIED Requirements

### Requirement: BBRv3 as default congestion control
The system's default TCP congestion control SHALL be BBRv3, Google's `tcp_bbr3` module under its name `bbr3`, and the default queueing discipline SHALL be fq. Mainline BBRv1 SHALL stay available under its own name, `bbr`, as a fallback that needs no other image.

#### Scenario: Check congestion control settings
- **WHEN** `net.ipv4.tcp_congestion_control` and `net.core.default_qdisc` are read after boot
- **THEN** they are `bbr3` and `fq` respectively

#### Scenario: Router-originated connections use BBR
- **WHEN** the router itself opens a TCP connection
- **THEN** `ss -ti` shows bbr3 as the congestion control for that connection

#### Scenario: BBRv1 stays available
- **WHEN** `net.ipv4.tcp_available_congestion_control` is read after boot
- **THEN** it lists `bbr` beside `bbr3`

### Requirement: BBRv3 is the only kernel source change
The only patches that modify kernel source SHALL be the BBRv3 set, and they MUST NOT include NAT, fullcone, shortcut-fe, or other forwarding acceleration patches. The BBRv3 set SHALL add BBRv3 beside BBRv1 and leave BBRv1's source as mainline has it.

#### Scenario: Audit kernel patches
- **WHEN** all patches in the patch queue that modify kernel source are listed
- **THEN** only the BBRv3 series is among them

#### Scenario: Audit BBRv1's source
- **WHEN** the files that the kernel patches change are listed
- **THEN** `net/ipv4/tcp_bbr3.c` is among them, and `net/ipv4/tcp_bbr.c` is not
