# network/wan Specification

## Purpose
Define WAN connectivity and forwarding behavior: PPPoE dial-up without baked-in credentials, path-MTU TCP MSS clamping, DHCPv6 prefix delegation without NAT66, default-deny inbound IPv6 firewalling, and kernel software flowtable offload compatible with `einat`.

## Requirements

### Requirement: PPPoE dial-up
Default WAN configuration SHALL dial PPPoE over each board's upstream-assigned physical WAN port (`eth0` on NanoPi R4S; `eth1` on NanoPi R6S). PPPoE credentials SHALL be provisioned at runtime and MUST NOT be embedded in built firmware images. Factory network defaults SHALL initialize solely on fresh setups; config-preserving upgrades MUST retain existing user network settings and credentials.

#### Scenario: Image contains no credentials
- **WHEN** `/etc/config/network` in a freshly built image is inspected
- **THEN** `wan` uses protocol `pppoe` on the board's designated WAN NIC with empty username and password fields

#### Scenario: Upgrade keeps the pushed configuration
- **WHEN** PPPoE credentials and custom network settings are pushed prior to a config-preserving A/B upgrade
- **THEN** both the credentials and custom network settings remain intact after booting the upgraded slot

#### Scenario: Dial after pushing credentials
- **WHEN** valid PPPoE credentials are pushed to the router
- **THEN** `pppoe-wan` establishes a PPP session and acquires an ISP-assigned IPv4 address

### Requirement: MSS clamping
TCP SYN packets forwarded across the WAN interface SHALL have their TCP Maximum Segment Size (MSS) clamped automatically to fit the PPPoE path MTU.

#### Scenario: LAN host opens a TCP connection
- **WHEN** a LAN client initiates a TCP connection across `pppoe-wan`
- **THEN** the SYN packet arriving at the remote peer advertises an MSS of at most `1452` bytes

### Requirement: IPv6 prefix delegation
The router SHALL request a delegated IPv6 prefix via DHCPv6-PD over `pppoe-wan` and distribute global IPv6 addresses to LAN hosts via SLAAC Router Advertisements and DHCPv6 without performing NAT66.

#### Scenario: LAN host gets IPv6
- **WHEN** a LAN client joins the network while WAN IPv6 prefix delegation is active
- **THEN** the client receives a global IPv6 address inside the delegated prefix and reaches external IPv6 hosts directly

### Requirement: IPv6 inbound firewall
Unsolicited inbound IPv6 connections arriving from WAN toward LAN hosts SHALL be rejected by default unless explicitly permitted by a firewall rule or PCP pinhole.

#### Scenario: External host connects to an internal IPv6 address
- **WHEN** an external IPv6 host initiates an unsolicited TCP connection to a LAN client's global IPv6 address
- **THEN** the router's firewall rejects the inbound connection

### Requirement: No ruleset, no way in
When nftables refuses the firewall's ruleset and none is loaded yet, as at a boot, the router SHALL load a fallback that forwards nothing and accepts new connections only from zones whose input policy accepts them, so neither the router nor a LAN host is open to the WAN. The LAN SHALL still reach the router to repair the configuration.

#### Scenario: The firewall's rules fail to load
- **WHEN** the firewall starts as at a boot with a configuration nftables refuses, and an internet host connects to the router's web server and to a LAN host's global IPv6 address
- **THEN** neither connection is accepted, no LAN client reaches the internet, and LAN clients still reach the router

### Requirement: Software acceleration does not bypass NAT
Linux software flowtable forwarding offload SHALL be enabled while preserving `einat` full-cone IPv4 address translation on offloaded flows.

#### Scenario: Check acceleration and source address while downloading
- **WHEN** a LAN client sustains an active TCP download over WAN and conntrack flowtable state plus external peer source IP are inspected
- **THEN** the flow carries the hardware/software offload flag in conntrack and every packet reaching the external peer retains the router's translated WAN IPv4 address
