# network/transparent-proxy Specification

## Purpose
Provide rule-based transparent proxying for the LAN, containers, overlay-network devices and the router itself, by the backend the proxy runs: honk binds the LAN side and the WAN and forwards direct traffic entirely in the kernel; sing-box takes them into its TUN and sends direct by address, port, process or user in the kernel. Either way the router's lifelines go direct whatever the rules say, and a stopped backend leaves the traffic direct.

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

### Requirement: sing-box's TUN takes the LAN side and the router's own traffic
sing-box SHALL take, through its TUN, the traffic that comes in from br-lan, and from podman0, tailscale0 and wg0 whenever they exist, matched by their names, a device that appears later included, and the router's own, and no other interface's. Its routing rules SHALL come after Tailscale's, for IPv4 and IPv6, and it SHALL go on proxying through a redial's new WAN without a restart.

#### Scenario: Check sing-box's datapath
- **WHEN** sing-box runs and its nftables table and routing rules are inspected
- **THEN** its table takes what comes in from lo, br-lan, podman0, tailscale0 and wg0 alone, by name, its pre-match chain is there, its routing rules are at priorities 1, 9000 to 9002, 32768 and 32769 for IPv4 and IPv6, and no honk program is attached anywhere

#### Scenario: The WAN after a redial
- **WHEN** sing-box runs and PPPoE redials
- **THEN** within 60 seconds of the new session the router's traffic to a proxied target leaves through the proxy node again, and so does the LAN's

### Requirement: Rule-based traffic splitting
Traffic from bound interfaces SHALL be split by the proxy's rules, whichever backend runs:
- Direct traffic that the rules decide by its address, port, process or user SHALL be forwarded by the kernel, without entering the backend's user space, and so SHALL, with honk, direct traffic decided by its name;
- Proxied traffic SHALL leave through the configured proxy node.

#### Scenario: Access a direct target
- **WHEN** a LAN client accesses a target that the rules classify as direct
- **THEN** the connection succeeds, the target sees the router's WAN address as the source, and the router shows no connection from the backend's process to that target

#### Scenario: Access a proxied target
- **WHEN** a LAN client accesses a target that the rules classify as proxied
- **THEN** the connection succeeds, and the target sees the proxy node's egress address as the source

### Requirement: Router-originated traffic split by rule
Traffic the router's own processes send out of the WAN SHALL be split by the proxy's rules as the LAN's is, after the router's lifelines. On the cgroup2 root honk SHALL attach only its `sock_ops` program, which acts only on sockets in honk's own network namespace, and its socket-identity programs, which record the process that owns a socket and allow every socket operation.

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
Whatever the model's rules say, the traffic of the router's DHCP clients, its time sync, its DNS forwarder, its Tailscale daemon and its Cloudflare tunnel's connector SHALL go direct, and so SHALL each WireGuard interface's own packets, which carry the proxy's bypass mark, so that the router stays online, on time, resolving names and reachable while the proxy is not. Traffic without that mark, a LAN host's among it, SHALL go by the rules from any port.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** the proxy runs with rules that send every target through the proxy, and each lifeline's process the backend tells by its program or its user, and the WireGuard interface, reach an external target
- **THEN** the target sees the router's WAN address as the source of each

#### Scenario: A WireGuard listen port changed
- **WHEN** the WireGuard interface's listen port is changed in the network configuration while the proxy runs with rules that send every target through the proxy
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
The selected backend SHALL run the configuration the proxy engine renders for it from the proxy's model, and a changed model SHALL reload it without ending its process. The full model (subscriptions, nodes and the API token) MUST NOT be preinstalled in the firmware image; its canonical copy lives in the private config repository. The backend SHALL start at boot only while its start-at-boot switch is on, and the image SHALL ship every backend off.

#### Scenario: A changed model
- **WHEN** the proxy's model is changed on the router and the engine's update runs
- **THEN** the backend reloads to apply it, the same process keeps running, and direct traffic is not interrupted during the reload

#### Scenario: Inspect the image
- **WHEN** the proxy's model in the firmware image is inspected
- **THEN** it is a template alone, without subscriptions, nodes or an API token, it leaves the API off, the backend's check of what the engine renders from it, as the backend's service would run it, passes, and no backend starts at boot

#### Scenario: Turn the proxy off
- **WHEN** the backend runs, it is stopped on the proxy's page, and its start-at-boot switch is turned off there
- **THEN** it stops, its datapath is gone, and it does not start at the next boot

### Requirement: A start that needs nothing from the internet
The backend SHALL start, and hold its datapath, whether or not the lists its rules name can be fetched, as at a boot before the WAN is up. A rule whose list has not arrived SHALL match nothing, and the list SHALL be fetched in the background, a failed fetch tried again within a minute.

#### Scenario: A list that cannot be fetched
- **WHEN** the model's rules name a list by its code and nothing answers where the list is fetched from, and the backend is started
- **THEN** it holds its datapath, and traffic to a proxied target leaves through the proxy node

### Requirement: A reload hands over what changed
A reload of the backend's service SHALL render the model and make the running backend take its configuration only when that differs from the one it runs. A backend that ended, and is to be started again, SHALL start with that configuration. A configuration the backend's check refuses SHALL leave the backend running as it is. A stopped backend SHALL stay stopped.

#### Scenario: A reload without a change
- **WHEN** the running backend's service is reloaded and nothing has changed
- **THEN** the same process runs on, and nothing of its datapath is made anew

#### Scenario: A configuration the backend refuses
- **WHEN** the backend's configuration becomes one its check refuses, and its service is reloaded
- **THEN** the reload fails, the same process runs on, and traffic to a proxied target still leaves through the proxy node

#### Scenario: A reload between two runs of the backend
- **WHEN** the backend is killed, and its service is reloaded with a changed model before the backend has been started again
- **THEN** the backend starts with the configuration of the changed model

### Requirement: Fall back to direct when stopped
When the backend stops or ends, what its datapath set up in the kernel SHALL be removed, and the traffic of the LAN and of the router SHALL fall back to direct forwarding by the kernel until the backend runs again. A stop of its service SHALL return once the backend and its datapath are gone, and a backend that ended by itself SHALL be started again however often it does.

#### Scenario: Stop the proxy
- **WHEN** the backend's service is stopped
- **THEN** its process and its datapath are gone when the stop returns, LAN clients and the router can still reach external networks, and all their traffic goes direct

#### Scenario: sing-box killed
- **WHEN** sing-box is killed
- **THEN** within 5 seconds its TUN, its tables and its routing rules are gone, and once procd has started it again the router holds one sing-box's routing rules, not two

#### Scenario: A backend that ends again and again
- **WHEN** the backend runs and the instance procd holds for it is inspected
- **THEN** procd starts it again 5 seconds after each end, without a limit

### Requirement: Register a health check
Each backend SHALL register a check with the health check. While the backend is the proxy's and starts at boot, the check passes only when it is running and its datapath is in place: honk's programs attached to every bound interface that currently exists, the WAN among them; sing-box's TUN, up, and its table. Otherwise the check passes.

#### Scenario: Proxy not running
- **WHEN** the health check runs while the backend runs without a part of its datapath, and again once the backend is stopped
- **THEN** the backend's check fails both times

#### Scenario: Programs missing from the WAN
- **WHEN** honk runs and one of its programs is detached from pppoe-wan
- **THEN** the honk check fails

#### Scenario: A backend that is not the proxy's
- **WHEN** the backend that is not selected is enabled at boot too, and refuses to start
- **THEN** its check passes

### Requirement: The router stays reachable from bound interfaces
While the proxy runs, connections from a bound interface to the router's own addresses SHALL reach the router's services, over IPv4 and IPv6.

#### Scenario: Connect to the router from the LAN
- **WHEN** the proxy runs, routing by address alone or with a domain rule, and a LAN client opens TCP connections to the router's web and SSH servers at each of its LAN addresses, IPv4 and IPv6, one to each every second for a minute
- **THEN** every connection is accepted and answered by the router's service

### Requirement: Web UI through the native API in token mode
honk's web UI SHALL be served only through honk's native API, and only in static-token mode. The native API SHALL be off unless the configuration enables it, MUST answer only from the LAN zone, and MUST NOT accept configuration writes; it SHALL take a page's calls from each allowed host's HTTPS origin, and no other site's. The firmware SHALL keep password login, anonymous loopback access and configuration writes off whatever the configuration on the router says, however it got there.

#### Scenario: Native API enabled with a token
- **WHEN** a configuration that enables the native API with a token is applied
- **THEN** the web UI opens from a LAN client with that token, and an API request from the LAN without the token is refused

#### Scenario: Native API from outside the LAN
- **WHEN** the native API is enabled and a request to it comes from the WAN or from the container bridge
- **THEN** it gets no response, while the same requests reach other destinations

#### Scenario: Password login in the configuration
- **WHEN** a configuration written on the router enables the native API with a token, password login, anonymous loopback access and configuration writes
- **THEN** honk runs with the token alone: a LAN request without it is refused, and the API reports its configuration as not writable

#### Scenario: A page under an allowed host
- **WHEN** a page under a host the model allows, served through a TLS proxy that keeps that Host, calls the native API, and so does a page of another site
- **THEN** the first call is answered, and the second is refused

### Requirement: sing-box's API in token mode
sing-box's own API SHALL be off unless the model enables it, SHALL answer only a call with the model's token, and only from the LAN zone, and SHALL take a page's calls from each allowed host's HTTPS origin, and no other site's. With the model's web UI it SHALL serve the sing-box dashboard the firmware ships, as it is: sing-box SHALL download no dashboard and update none.

#### Scenario: API enabled with a token
- **WHEN** a model that enables the API with a token is applied
- **THEN** a LAN call with the token gets sing-box's version, and one without it is refused as unauthenticated

#### Scenario: The dashboard from the firmware
- **WHEN** a model that enables the API with its web UI is applied
- **THEN** the LAN gets the firmware's copy of the dashboard, and sing-box downloads none

#### Scenario: A page under an allowed host
- **WHEN** a page under a host the model allows, served through a TLS proxy, calls the API, and so does a page of another site
- **THEN** the first page may call it, and the browser does not let the second

#### Scenario: API from outside the LAN
- **WHEN** the API is enabled and a request to it comes from the WAN or from the container bridge
- **THEN** it gets no response, while the same requests reach other destinations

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

### Requirement: sing-box leaves the firewall alone
sing-box SHALL neither write the firewall's rules nor reload the firewall, as it starts, stops or restarts: the firmware's own rules SHALL let in and through the TUN's traffic, and in the connections sing-box's table redirects to the router from each device of the LAN side, whatever else the device's zone may reach. sing-box's table SHALL stay in place, unchanged, through every reload of the firewall while sing-box runs.

#### Scenario: Restart sing-box
- **WHEN** sing-box restarts
- **THEN** the firewall's input chain keeps its rules, by their handles, `/etc/nftables.d` holds nothing, and the firmware's rule accepts what comes in from the TUN

#### Scenario: Reload the firewall while sing-box runs
- **WHEN** sing-box runs and the firewall reloads
- **THEN** sing-box's table is still there with the same rules, and the LAN's traffic to a proxied target leaves through the proxy node

### Requirement: Multipath TCP clients do not wait for sing-box
sing-box's datapath SHALL take a connection that a client of the LAN side opens with Multipath TCP as plain TCP, from its first packet on.

#### Scenario: A Multipath TCP connection to a proxied target
- **WHEN** a LAN client that asks for Multipath TCP connects to a target that the rules classify as proxied
- **THEN** the connection is made within 2 seconds, before the client would try without Multipath TCP, and the target sees the proxy node's egress address

### Requirement: honk withstands a stream of new flows
honk SHALL keep running while new flows wait for its decision faster than it decides them; a flow it cannot decide in time SHALL be dropped, and SHALL NOT end the process.

#### Scenario: New UDP flows faster than honk decides them
- **WHEN** new UDP flows wait for honk's decision at 200 a second for three minutes
- **THEN** the same honk process runs on, and once the flows that waited are decided, new UDP flows go direct again

### Requirement: No other listeners
In the router's own network namespace, the backend SHALL listen on no port other than its DNS listener on the loopback address and, when enabled, its API. sing-box SHALL also listen where its own table sends what it redirects, refusing there every connection it did not redirect, and on its TUN's addresses.

#### Scenario: Inspect honk's sockets
- **WHEN** honk runs with the native API off and the listening sockets of the router's network namespace are inspected
- **THEN** honk's only listener there is the DNS listener on 127.0.0.1

#### Scenario: Inspect sing-box's sockets
- **WHEN** sing-box runs with its API off and the listening sockets of the router's network namespace are inspected
- **THEN** sing-box's listeners there are the DNS listener on 127.0.0.1, its stack on its TUN's addresses, and the ports its table redirects to, which its input chain refuses every connection it did not redirect

### Requirement: honk with its datapath's capabilities alone
The router SHALL run honk as root with the capabilities its datapath takes as its only ones, effective, permitted and bounding alike: eBPF and performance monitoring, the network's administration, raw sockets, binding low ports, and system administration for its network namespace's mounts. It SHALL keep honk from gaining another through a program it runs (no_new_privs).

#### Scenario: Inspect honk's privileges
- **WHEN** honk runs with the test configuration
- **THEN** honk runs as root with CAP_BPF, CAP_PERFMON, CAP_NET_ADMIN, CAP_NET_RAW, CAP_NET_BIND_SERVICE and CAP_SYS_ADMIN alone in its effective, permitted and bounding sets, and has no_new_privs set

### Requirement: sing-box with its datapath's capabilities alone
The router SHALL run sing-box, and the wrapper procd starts it with, as the user `sing-box`, with the capabilities sing-box's datapath takes as their only ones, effective, permitted, bounding and ambient alike: the network's administration, raw sockets, binding low ports, and reading another process's `/proc` for a rule's process name. It SHALL keep them from gaining another through a program they run (no_new_privs).

#### Scenario: Inspect sing-box's privileges
- **WHEN** sing-box runs with the test model
- **THEN** sing-box and its wrapper run as the user `sing-box` with CAP_NET_ADMIN, CAP_NET_RAW, CAP_NET_BIND_SERVICE, CAP_SYS_PTRACE and CAP_DAC_READ_SEARCH alone in their effective, permitted, bounding and ambient sets, and have no_new_privs set

### Requirement: A client never gets a connection its target has closed
The backend MAY connect to a proxied target ahead of the client the connection is for. A connection made ahead that its target has closed SHALL NOT be given to a client, whatever the target sent on it before closing: the client's connection SHALL then be made anew. A connection made ahead whose target has sent bytes and keeps it open MAY be given to a client, with those bytes.

#### Scenario: Connect repeatedly to a target that answers and closes
- **WHEN** a LAN client connects again and again, seconds apart, to a proxied target that answers each connection at once and closes it
- **THEN** no answer the client reads was made more than a second before the client connected
