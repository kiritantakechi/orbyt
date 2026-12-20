# network/transparent-proxy Specification

## Purpose
Provide rule-based transparent proxying for the LAN, containers, overlay-network devices and the router itself: honk binds the LAN side and the WAN, direct traffic is forwarded entirely in the kernel, and the router's lifelines go direct whatever the rules say.

## Requirements

### Requirement: Bind the LAN side and the WAN
honk SHALL bind br-lan, plus podman0, tailscale0 and wg0 when they exist, as the LAN side, with the ports of the bridges among them, and the interface that carries the IPv4 default route as the WAN, and no other interface: not the Ethernet port PPPoE runs on. An interface to bind that appears after honk starts, a redial's new WAN among them, SHALL be bound within 60 seconds of appearing, also while honk is still starting or reloading.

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

### Requirement: Rule-based traffic splitting
Traffic from bound interfaces SHALL be split by honk's rules:
- Direct traffic SHALL be forwarded directly by the kernel, without entering honk's user space;
- Proxied traffic SHALL leave through the configured proxy node.

#### Scenario: Access a direct target
- **WHEN** a LAN client accesses a target that the rules classify as direct
- **THEN** the connection succeeds, the target sees the router's WAN address as the source, and the router shows no connection from the honk process to that target

#### Scenario: Access a proxied target
- **WHEN** a LAN client accesses a target that the rules classify as proxied
- **THEN** the connection succeeds, and the target sees the proxy node's egress address as the source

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
Whatever the configuration's rules say, the traffic of the router's DHCP clients, its time sync, its DNS forwarder, its Tailscale daemon and its Cloudflare tunnel's connector SHALL go direct, and so SHALL each WireGuard interface's own packets, which carry honk's bypass mark, so that the router stays online, on time, resolving names and reachable while the proxy is not. Traffic without that mark, a LAN host's among it, SHALL go by the rules from any port.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** honk runs with rules that send every target through the proxy, and each lifeline's process, and the WireGuard interface, reach an external target
- **THEN** the target sees the router's WAN address as the source of each

#### Scenario: A WireGuard listen port changed
- **WHEN** the WireGuard interface's listen port is changed in the network configuration while honk runs with rules that send every target through the proxy
- **THEN** the interface's packets from the new port go direct

#### Scenario: A LAN host on WireGuard's port
- **WHEN** a LAN host sends UDP from WireGuard's listen port to a target the rules send through the proxy
- **THEN** the datagram is not sent direct

### Requirement: Cover both IPv4 and IPv6
Splitting SHALL apply to both the IPv4 and the IPv6 traffic of the LAN.

#### Scenario: Access a proxied target over IPv6
- **WHEN** a LAN client accesses a target that the rules classify as proxied, over IPv6
- **THEN** the traffic leaves through the proxy node

### Requirement: The WAN's IPv6 stays its DHCPv6 client's
Binding the WAN SHALL NOT turn on the kernel's own handling of router advertisements there: the WAN's IPv6 addresses and routes SHALL be those its DHCPv6 client configures.

#### Scenario: IPv6 on the WAN honk holds
- **WHEN** honk holds pppoe-wan and wan6 is up
- **THEN** pppoe-wan's `accept_ra` is 0, and the kernel has added no route from a router advertisement there

### Requirement: Optional CPU pinning
honk SHALL be placed by the scheduler by default. An option SHALL pin it to the board's big cores instead: the CPUs with the highest capacity. These are the Cortex-A72 cores cpu4-5 on the NanoPi R4S, and the Cortex-A76 cores cpu4-7 on the NanoPi R6S.

#### Scenario: Enable CPU pinning
- **WHEN** the pinning option is enabled and honk restarts
- **THEN** honk runs only on the CPUs with the highest capacity, and its programs are on the bound interfaces again

#### Scenario: Disable CPU pinning
- **WHEN** the pinning option is disabled again and honk reloads
- **THEN** honk runs on every CPU again

#### Scenario: Restart a pinned honk
- **WHEN** the pinning option is enabled and honk restarts again and again
- **THEN** every new honk runs only on the CPUs with the highest capacity

### Requirement: Configuration from the proxy's model
honk SHALL run the configuration the proxy engine renders from the proxy's model, and a changed model SHALL hot-reload honk without ending the honk process. The full model (subscriptions, nodes and the API token) MUST NOT be preinstalled in the firmware image; its canonical copy lives in the private config repository. honk SHALL start at boot only while its start-at-boot switch is on.

#### Scenario: A changed model
- **WHEN** the proxy's model is changed on the router and the engine's update runs
- **THEN** honk hot-reloads to apply it, the same honk process keeps running, and direct traffic is not interrupted during the reload

#### Scenario: Inspect the image
- **WHEN** the proxy's model in the firmware image is inspected
- **THEN** it is a template alone, without subscriptions, nodes or an API token, it leaves the API off, and honk's check of what the engine renders from it, as honk's service would run it, passes

#### Scenario: Turn the proxy off
- **WHEN** honk runs, it is stopped in LuCI, and its start-at-boot switch is turned off there
- **THEN** honk stops, no honk programs remain on the bound interfaces, and honk does not start at the next boot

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

### Requirement: The router stays reachable from bound interfaces
While honk runs, connections from a bound interface to the router's own addresses SHALL reach the router's services, over IPv4 and IPv6.

#### Scenario: Connect to the router from the LAN
- **WHEN** honk runs, routing by address alone or with a domain rule, and a LAN client opens TCP connections to the router's web and SSH servers at each of its LAN addresses, IPv4 and IPv6, one to each every second for a minute
- **THEN** every connection is accepted and answered by the router's service

### Requirement: Web UI through the native API in token mode
honk's web UI SHALL be served only through honk's native API, and only in static-token mode. The native API SHALL be off unless the configuration enables it, MUST answer only from the LAN zone, and MUST NOT accept configuration writes. The firmware SHALL keep password login, anonymous loopback access and configuration writes off whatever the configuration on the router says, however it got there.

#### Scenario: Native API enabled with a token
- **WHEN** a configuration that enables the native API with a token is applied
- **THEN** the web UI opens from a LAN client with that token, and an API request from the LAN without the token is refused

#### Scenario: Native API from outside the LAN
- **WHEN** the native API is enabled and a request to it comes from the WAN or from the container bridge
- **THEN** it gets no response, while the same requests reach other destinations

#### Scenario: Password login in the configuration
- **WHEN** a configuration written on the router enables the native API with a token, password login, anonymous loopback access and configuration writes
- **THEN** honk runs with the token alone: a LAN request without it is refused, and the API reports its configuration as not writable

### Requirement: honk's netfilter hook outlives firewall reloads
honk's own nftables table SHALL stay in place, unchanged, through every reload of the firewall while honk runs, and SHALL be gone once honk has stopped. A firewall reload drops the packets waiting in honk's queue for its decision; honk SHALL keep running and deciding through it.

#### Scenario: Reload the firewall
- **WHEN** honk runs and the firewall reloads
- **THEN** honk's nftables table is still there with the same rules

#### Scenario: Reload the firewall while flows wait for honk
- **WHEN** new UDP flows wait in honk's queue for its decision and the firewall reloads again and again
- **THEN** the same honk process runs on, and once the flows that waited are decided, new UDP flows go direct again

#### Scenario: Stop the proxy after a reload
- **WHEN** the firewall has reloaded and honk is then stopped
- **THEN** honk's nftables table is gone

### Requirement: honk withstands a stream of new flows
honk SHALL keep running while new flows wait for its decision faster than it decides them; a flow it cannot decide in time SHALL be dropped, and SHALL NOT end the process.

#### Scenario: New UDP flows faster than honk decides them
- **WHEN** new UDP flows wait for honk's decision at 200 a second for three minutes
- **THEN** the same honk process runs on, and once the flows that waited are decided, new UDP flows go direct again

### Requirement: No other listeners
In the router's own network namespace, honk SHALL listen on no port other than its DNS listener on the loopback address and, when enabled, the native API.

#### Scenario: Inspect honk's sockets
- **WHEN** honk runs with the native API off and the listening sockets of the router's network namespace are inspected
- **THEN** honk's only listener there is the DNS listener on 127.0.0.1

### Requirement: honk with its datapath's capabilities alone
The router SHALL run honk as root with the capabilities its datapath takes as its only ones, effective, permitted and bounding alike: eBPF and performance monitoring, the network's administration, raw sockets, binding low ports, and system administration for its network namespace's mounts. It SHALL keep honk from gaining another through a program it runs (no_new_privs).

#### Scenario: Inspect honk's privileges
- **WHEN** honk runs with the test configuration
- **THEN** honk runs as root with CAP_BPF, CAP_PERFMON, CAP_NET_ADMIN, CAP_NET_RAW, CAP_NET_BIND_SERVICE and CAP_SYS_ADMIN alone in its effective, permitted and bounding sets, and has no_new_privs set

### Requirement: A client never gets a connection its target has closed
honk MAY connect to a proxied target ahead of the client the connection is for. A connection made ahead that its target has closed SHALL NOT be given to a client, whatever the target sent on it before closing: the client's connection SHALL then be made anew. A connection made ahead whose target has sent bytes and keeps it open MAY be given to a client, with those bytes.

#### Scenario: Connect repeatedly to a target that answers and closes
- **WHEN** a LAN client connects again and again, seconds apart, to a proxied target that answers each connection at once and closes it
- **THEN** no answer the client reads was made more than a second before the client connected
