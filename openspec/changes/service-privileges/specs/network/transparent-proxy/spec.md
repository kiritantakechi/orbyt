# Spec Delta

## ADDED Requirements

### Requirement: honk with its datapath's capabilities alone
The router SHALL run honk as root with the capabilities its datapath takes as its only ones, effective, permitted and bounding alike: eBPF and performance monitoring, the network's administration, raw sockets, binding low ports, and system administration for its network namespace's mounts. It SHALL keep honk from gaining another through a program it runs (no_new_privs).

#### Scenario: Inspect honk's privileges
- **WHEN** honk runs with the test configuration
- **THEN** honk runs as root with CAP_BPF, CAP_PERFMON, CAP_NET_ADMIN, CAP_NET_RAW, CAP_NET_BIND_SERVICE and CAP_SYS_ADMIN alone in its effective, permitted and bounding sets, and has no_new_privs set
