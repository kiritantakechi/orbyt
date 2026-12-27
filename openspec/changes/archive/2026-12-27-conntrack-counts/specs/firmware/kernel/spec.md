# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: BBRv3 is the only kernel source change`
- TO: `### Requirement: BBRv3 and conntrack's counts are the only kernel source changes`

## MODIFIED Requirements

### Requirement: BBRv3 and conntrack's counts are the only kernel source changes
The only patches that modify kernel source SHALL be the BBRv3 set and the fix that keeps conntrack's counts whole when they are read, and they MUST NOT include NAT, fullcone, shortcut-fe, or other forwarding acceleration patches. The BBRv3 set SHALL add BBRv3 beside BBRv1 and leave BBRv1's source as mainline has it.

#### Scenario: Audit kernel patches
- **WHEN** all patches in the patch queue that modify kernel source are listed
- **THEN** only the BBRv3 series and the fix of conntrack's counts are among them

#### Scenario: Audit BBRv1's source
- **WHEN** the files that the kernel patches change are listed
- **THEN** `net/ipv4/tcp_bbr3.c` is among them, and `net/ipv4/tcp_bbr.c` is not
