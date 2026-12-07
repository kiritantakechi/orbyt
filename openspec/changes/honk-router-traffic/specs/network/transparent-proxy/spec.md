# Spec Delta

## REMOVED Requirements

### Requirement: Bind LAN-side interfaces only
**Reason**: honk binds the WAN interface too (honk-router-traffic D1), and a requirement's name cannot change in place.
**Migration**: "Bind the LAN side and the WAN", below, holds its scenarios, the WAN's programs in place of none, and a redial's new WAN.

### Requirement: Router-originated traffic goes direct
**Reason**: The router's own traffic is split by rule (honk-router-traffic D1), apart from its lifelines (D2).
**Migration**: "Router-originated traffic split by rule" and "The router's lifelines go direct", below; the scenario of the cgroup programs moves to the first.

## ADDED Requirements

### Requirement: Bind the LAN side and the WAN
honk SHALL bind br-lan, plus podman0 and tailscale0 when they exist, as the LAN side, with the ports of the bridges among them, and the interface that carries the IPv4 default route as the WAN, and no other interface: not the Ethernet port PPPoE runs on. An interface to bind that appears after honk starts, a redial's new WAN among them, SHALL be bound within 60 seconds of appearing, also while honk is still starting or reloading.

#### Scenario: Check programs on each interface
- **WHEN** honk is running and the BPF programs attached to each interface are inspected
- **THEN** br-lan has honk's LAN programs and pppoe-wan its WAN programs, and no interface but the LAN side, its bridges' ports and pppoe-wan has any, the WAN's Ethernet port none

#### Scenario: Container bridge appears after the proxy
- **WHEN** honk is already running and only then podman0 is created
- **THEN** within 60 seconds honk programs appear on podman0, and container traffic starts being split by rule

#### Scenario: Container bridge appears while the proxy starts
- **WHEN** podman0 is created right after honk was started anew, before honk is ready
- **THEN** within 60 seconds honk programs appear on podman0

#### Scenario: The WAN after a redial
- **WHEN** honk is running and PPPoE redials
- **THEN** within 60 seconds of the new session honk's WAN programs are on the new pppoe-wan, and the router's traffic to a proxied target leaves through the proxy node again

### Requirement: Router-originated traffic split by rule
Traffic the router's own processes send out of the WAN SHALL be split by honk's rules as the LAN's is, after the router's lifelines. On the cgroup2 root honk SHALL attach only its `sock_ops` program, which acts only on sockets in honk's own network namespace, and its socket-identity programs, which record the process that owns a socket and allow every socket operation.

#### Scenario: Router accesses a proxied target
- **WHEN** a command on the router accesses a target that the rules classify as proxied
- **THEN** the target sees the proxy node's egress address as the source

#### Scenario: Router accesses a direct target
- **WHEN** a command on the router accesses a target that the rules classify as direct
- **THEN** the target sees an address of the router's own as the source: over IPv4 its WAN address, over IPv6 one of its global addresses

#### Scenario: Check the cgroup programs
- **WHEN** honk is running and the BPF programs attached to the cgroup2 root are inspected
- **THEN** honk's programs there are its `sock_ops` program and its socket-identity programs on socket creation, `connect` and `sendmsg`, and nothing else

### Requirement: The router's lifelines go direct
Whatever the configuration's rules say, the traffic of the router's DHCP clients, its time sync, its Tailscale daemon and its Cloudflare tunnel's connector SHALL go direct, and so SHALL the traffic from the UDP port each WireGuard interface of the network configuration listens on, so that the router stays online, on time and reachable while the proxy is not.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** honk runs with rules that send every target through the proxy, and each lifeline's process, and the WireGuard interface's listen port, reach an external target
- **THEN** the target sees the router's WAN address as the source of each

#### Scenario: A WireGuard listen port changed
- **WHEN** the WireGuard interface's listen port is changed in the network configuration while honk runs with rules that send every target through the proxy
- **THEN** traffic from the new port goes direct

### Requirement: The WAN's IPv6 stays its DHCPv6 client's
Binding the WAN SHALL NOT turn on the kernel's own handling of router advertisements there: the WAN's IPv6 addresses and routes SHALL be those its DHCPv6 client configures.

#### Scenario: IPv6 on the WAN honk holds
- **WHEN** honk holds pppoe-wan and wan6 is up
- **THEN** pppoe-wan's `accept_ra` is 0, and the kernel has added no route from a router advertisement there

## MODIFIED Requirements

### Requirement: Fall back to direct when stopped
When honk stops or crashes, the honk programs on bound interfaces SHALL be removed, and the traffic of the LAN and of the router SHALL fall back to direct forwarding by the kernel.

#### Scenario: Stop the proxy
- **WHEN** the honk service is stopped
- **THEN** LAN clients and the router can still reach external networks, and all their traffic goes direct

### Requirement: Register a health check
honk SHALL register a check with the health check: the check passes only when honk is running and its programs are attached to every bound interface that currently exists, the WAN among them.

#### Scenario: Proxy not running
- **WHEN** the health check runs while the honk process is not running
- **THEN** the honk check fails

#### Scenario: Programs missing from the WAN
- **WHEN** honk runs and one of its programs is detached from pppoe-wan
- **THEN** the honk check fails
