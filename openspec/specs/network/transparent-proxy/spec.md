# network/transparent-proxy Specification

## Purpose
Provide rule-based IPv4/IPv6 transparent proxying across LAN, container bridges, VPN overlays, and router-originated traffic via either `honk` (eBPF kernel-bypass direct forwarding) or `sing-box` (TUN + `nftables` kernel bypass for IP/port/process/user direct rules), while guaranteeing direct bypass for critical router lifelines and automatic fallback to direct kernel routing whenever stopped.

## Requirements

### Requirement: Bind the LAN side and the WAN
`honk` SHALL attach LAN hooks strictly to `br-lan` (including its member bridge ports) plus `podman0`, `tailscale0`, and `wg0` when present, and WAN hooks strictly to the active IPv4 default-route egress interface (excluding the underlying raw Ethernet parent of `pppoe-wan`). Eligible interfaces created after `honk` starts—including recreated PPPoE interfaces—SHALL be bound within 60 seconds, even if appearing during startup or reload.

#### Scenario: Check programs on each interface
- **WHEN** `honk` is running and eBPF attachments across all network interfaces are inspected
- **THEN** `br-lan` (and bridge ports) carry `honk`'s LAN programs, `pppoe-wan` carries its WAN programs, and the underlying raw WAN Ethernet NIC carries none

#### Scenario: Container bridge appears after the proxy
- **WHEN** `podman0` is created after `honk` is already running
- **THEN** `honk` attaches its LAN eBPF programs to `podman0` within 60 seconds and splits container flows by rule

#### Scenario: Container bridge appears while the proxy starts
- **WHEN** `podman0` appears immediately after `honk` starts, before initial readiness finishes
- **THEN** `honk` attaches its programs to `podman0` within 60 seconds

#### Scenario: The WAN after a redial
- **WHEN** PPPoE disconnects and redials while `honk` is running
- **THEN** `honk` attaches its WAN programs to the new `pppoe-wan` device within 60 seconds and resumes proxying router-originated flows

### Requirement: sing-box's TUN takes the LAN side and the router's own traffic
`sing-box` SHALL steer traffic from `lo`, `br-lan`, and (when present or created later) `podman0`, `tailscale0`, and `wg0`—matched strictly by interface name—into its TUN interface, excluding all other interfaces. Its IPv4 and IPv6 policy-routing rules SHALL order after Tailscale's rules, and proxying SHALL survive PPPoE WAN redials automatically without restarting `sing-box`.

#### Scenario: Check sing-box's datapath
- **WHEN** `sing-box` is running and its `nftables` table and `ip rule` entries are inspected
- **THEN** its table matches ingress strictly from `lo`, `br-lan`, `podman0`, `tailscale0`, and `wg0` by name with its pre-match chain intact, IPv4/IPv6 policy rules sit at priorities `1`, `9000..9002`, `32768`, and `32769`, and zero `honk` eBPF hooks exist

#### Scenario: The WAN after a redial
- **WHEN** PPPoE redials onto a new session while `sing-box` is running
- **THEN** both router-originated and LAN flows to proxied destinations resume egressing through the proxy node within 60 seconds

### Requirement: Rule-based traffic splitting
Traffic arriving on bound interfaces SHALL be split according to model routing rules under either backend:
- `direct` flows matched by IP, port, process, or UID/user SHALL be forwarded directly in kernel space without entering backend userspace (and under `honk`, domain-matched `direct` flows as well);
- proxied flows SHALL egress via the selected outbound proxy node.

#### Scenario: Access a direct target
- **WHEN** a LAN client connects to an external host matched by a `direct` rule
- **THEN** the connection succeeds showing the router's WAN IP at the destination, with zero backend userspace sockets opened to that destination

#### Scenario: Access a proxied target
- **WHEN** a LAN client connects to an external host matched by a proxy rule
- **THEN** the connection succeeds and the destination observes the upstream proxy node's egress IP

### Requirement: Router-originated traffic split by rule
Router-originated WAN traffic (outside bypassed lifelines) SHALL follow the same split-routing rules as LAN traffic. On the root `cgroup2` hierarchy, `honk` SHALL attach strictly its namespace-scoped `sock_ops` program and non-blocking socket-identity tracking programs (on socket create, `connect`, and `sendmsg`).

#### Scenario: Router accesses a proxied target
- **WHEN** a local process on the router connects to a proxied destination
- **THEN** the destination observes the proxy node's egress IP address

#### Scenario: Router accesses a direct target
- **WHEN** a local process on the router connects to a `direct` destination
- **THEN** the destination observes the router's own WAN IPv4 or global IPv6 address

#### Scenario: Check the cgroup programs
- **WHEN** root `cgroup2` eBPF attachments are inspected while `honk` is running
- **THEN** only `honk`'s `sock_ops` program and its socket-identity programs on socket creation, `connect`, and `sendmsg` are attached

### Requirement: The router's lifelines go direct
Regardless of user routing rules, critical router control-plane traffic—DHCP/DHCPv6 clients, NTP time sync, `dnsmasq` upstream queries, `tailscaled`, `derper`, `cloudflared`, and `wg0` encrypted WireGuard transport packets carrying the proxy-bypass packet mark—SHALL always egress directly over WAN so connectivity, time, DNS, and remote access survive broken proxy nodes. Unmarked traffic (including LAN packets spoofing WireGuard's UDP port) SHALL still follow proxy rules.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** routing rules proxy all destinations (`0.0.0.0/0` and `::/0`) and each lifeline daemon plus `wg0` contacts an external endpoint
- **THEN** the external endpoint observes the router's direct WAN IP for every lifeline flow

#### Scenario: A WireGuard listen port changed
- **WHEN** `wg0`'s UDP listen port is changed in UCI network config while catch-all proxy rules are active
- **THEN** `wg0`'s outer encrypted UDP packets from the new port still bypass the proxy directly

#### Scenario: A LAN host on WireGuard's port
- **WHEN** a LAN host sends UDP packets using `wg0`'s listen port as its source port toward a proxied destination
- **THEN** those unmarked LAN packets do not bypass the proxy

### Requirement: Cover both IPv4 and IPv6
Rule-based traffic splitting SHALL apply uniformly to both IPv4 and IPv6 LAN traffic.

#### Scenario: Access a proxied target over IPv6
- **WHEN** a LAN client connects over IPv6 to a destination matched by a proxy rule
- **THEN** the IPv6 connection egresses through the configured proxy node

### Requirement: The WAN's IPv6 stays its DHCPv6 client's
Attaching proxy hooks to WAN MUST NOT enable kernel autonomous Router Advertisement processing (`accept_ra`) on `pppoe-wan`; WAN IPv6 addressing and default routes SHALL remain managed solely by `odhcp6c`.

#### Scenario: IPv6 on the WAN honk holds
- **WHEN** `honk` is attached to `pppoe-wan` with `wan6` up
- **THEN** `accept_ra` on `pppoe-wan` remains `0` and zero kernel-installed RA routes exist on `pppoe-wan`

### Requirement: Optional CPU pinning
By default, the kernel scheduler SHALL place `honk` freely across all CPU cores. Enabling the big-core affinity option SHALL pin `honk` strictly to highest-capacity performance cores (`cpu4-5` Cortex-A72 on NanoPi R4S; `cpu4-7` Cortex-A76 on NanoPi R6S).

#### Scenario: Enable CPU pinning
- **WHEN** CPU pinning is enabled and `honk` restarts
- **THEN** `honk`'s CPU affinity mask restricts it strictly to the board's performance cores while its eBPF hooks reattach normally

#### Scenario: Disable CPU pinning
- **WHEN** CPU pinning is subsequently disabled and `honk` reloads
- **THEN** `honk`'s affinity mask spans all available CPUs again

#### Scenario: Restart a pinned honk
- **WHEN** `honk` restarts repeatedly while CPU pinning is enabled
- **THEN** every spawned `honk` instance inherits the big-core CPU affinity mask

### Requirement: Configuration from the proxy's model
The active backend SHALL run the configuration rendered by `orbyt-proxy` and apply model updates via live in-process reload without terminating its PID. Shipped firmware images MUST NOT bundle real subscriptions, nodes, or API tokens (which live in the private config repository), and SHALL ship both backends disabled at boot, starting a backend on boot strictly when its boot-enable switch is on.

#### Scenario: A changed model
- **WHEN** `/etc/orbyt-proxy` is updated on the router and `orbyt-proxy` updates
- **THEN** the backend hot-reloads the new config inside the same PID without interrupting active `direct` flows

#### Scenario: Inspect the image
- **WHEN** built firmware image defaults are inspected
- **THEN** only the empty fallback template (with no subscriptions, nodes, or API token and API disabled) exists, its rendered config passes backend validation, and neither backend is enabled at boot

#### Scenario: Turn the proxy off
- **WHEN** a running backend is stopped and disabled at boot from LuCI
- **THEN** the backend process exits, its kernel datapath tears down completely, and it stays stopped on next boot

### Requirement: A start that needs nothing from the internet
Proxy backends SHALL start immediately and attach their kernel datapath even when remote rule-set lists are unreachable (such as at early boot before WAN dial-up). An unfetched list SHALL match nothing while background retries poll at least once per minute until it is fetched; a rule that names it SHALL still apply to the domains and addresses it names itself.

#### Scenario: A list that cannot be fetched
- **WHEN** routing rules reference a remote rule list whose download endpoint is unreachable and the backend starts
- **THEN** the backend attaches its datapath immediately and routes non-list proxied destinations through the proxy node

#### Scenario: A domain beside a list that cannot be fetched
- **WHEN** a `direct` rule names both a domain and a list whose download endpoint is unreachable, all other traffic is proxied, and a LAN client requests that domain
- **THEN** the connection goes direct

### Requirement: A reload hands over what changed
Reloading the backend init service SHALL re-render the model and signal the running daemon strictly when rendered output changed. If the daemon previously exited and is pending start, reload SHALL launch it with the latest rendered config; if validation rejects the new config, the running daemon SHALL keep serving its existing config uninterrupted; if administratively stopped, reload SHALL leave it stopped.

#### Scenario: A reload without a change
- **WHEN** the active backend service reloads with zero configuration changes
- **THEN** the existing daemon PID continues uninterrupted without recreating datapath hooks or TUN devices

#### Scenario: A configuration the backend refuses
- **WHEN** rendered backend configuration fails native validation during a service reload
- **THEN** the reload exits nonzero while the existing daemon PID continues forwarding proxied traffic

#### Scenario: A reload between two runs of the backend
- **WHEN** the backend process is killed and a service reload with an updated model runs before respawn completes
- **THEN** the respawned backend launches immediately with the updated configuration

### Requirement: Fall back to direct when stopped
Whenever the active backend stops or crashes, all kernel datapath state (`tcx` programs, TUN devices, `nftables` tables, and `ip rule` entries) SHALL be removed so LAN and router traffic immediately fall back to direct kernel routing. `service stop` SHALL return once process and datapath are gone, also when the daemon hangs, while crashes SHALL respawn every 5 seconds without a give-up limit.

#### Scenario: Stop the proxy
- **WHEN** the active proxy service is stopped
- **THEN** both the daemon and its kernel datapath are gone before `stop` returns, and LAN plus router traffic flow direct over WAN

#### Scenario: sing-box killed
- **WHEN** `sing-box` is killed with `SIGKILL`
- **THEN** its TUN interface, `nftables` table, and policy routes clean up within 5 seconds, and `procd` respawn installs a single clean set of routing rules without duplicates

#### Scenario: sing-box that does not end
- **WHEN** `sing-box` is held still so that it ignores its stop signal, and its service is stopped
- **THEN** `procd` kills it once its time to end is over, and `stop` returns with its TUN interface, `nftables` tables, and policy routes removed and router traffic flowing direct over WAN

#### Scenario: A backend that ends again and again
- **WHEN** `procd`'s registered respawn settings for the running proxy backend are inspected
- **THEN** `procd` is configured to respawn 5 seconds after exit with unlimited retries

### Requirement: Register a health check
Each proxy backend SHALL register a health check that passes immediately whenever that backend is unselected or disabled at boot. When selected and boot-enabled, the check SHALL pass strictly while the daemon is running with its complete datapath attached (`honk` programs on every existing target interface including WAN; `sing-box` TUN interface up plus its `nftables` table loaded).

#### Scenario: Proxy not running
- **WHEN** `orbyt-healthcheck` runs first while the active backend is missing part of its datapath and again while stopped
- **THEN** the backend health check fails in both cases

#### Scenario: Programs missing from the WAN
- **WHEN** `honk` is running but one of its eBPF programs is detached from `pppoe-wan`
- **THEN** `honk`'s health check fails

#### Scenario: A backend that is not the proxy's
- **WHEN** the unselected backend is erroneously enabled at boot and refuses to start
- **THEN** that unselected backend's health check still reports pass

### Requirement: The router stays reachable from bound interfaces
While the transparent proxy is active, connections from bound LAN-side interfaces targeting any of the router's own IPv4 or IPv6 addresses SHALL reach local router daemons directly without interception.

#### Scenario: Connect to the router from the LAN
- **WHEN** the proxy is running (with IP-only or domain rules) and a LAN client connects every second for 60 seconds to `uhttpd` and SSH across the router's IPv4 and IPv6 LAN addresses
- **THEN** every single TCP connection succeeds

### Requirement: Web UI through the native API in token mode
`honk`'s web UI and native HTTP API SHALL remain disabled unless explicitly enabled with a non-empty static token, MUST accept traffic solely from the LAN zone, MUST enforce read-only operation (no config writes), and SHALL allow CORS requests exclusively from configured `https://<host>` origins. Firmware startup wrappers MUST force password login, anonymous loopback bypass, and config writes off regardless of on-disk config edits.

#### Scenario: Native API enabled with a token
- **WHEN** a model enabling `honk`'s native API with a static token is applied
- **THEN** LAN requests presenting the token load the web UI and API, while unauthenticated LAN API calls are rejected

#### Scenario: Native API from outside the LAN
- **WHEN** the native API is enabled and HTTP requests arrive from WAN or `podman0`
- **THEN** those requests are dropped/blocked while normal traffic from those zones reaches permitted destinations

#### Scenario: Password login in the configuration
- **WHEN** an on-disk config file attempts to enable password auth, anonymous loopback access, and writable config alongside a static token
- **THEN** `honk` overrides those flags, requiring the static token on LAN requests and reporting configuration read-only

#### Scenario: A page under an allowed host
- **WHEN** cross-origin HTTPS requests call `honk`'s native API from an allowed host origin versus an unlisted origin
- **THEN** the allowed origin succeeds while the unlisted origin is rejected

### Requirement: sing-box's API in token mode
`sing-box`'s Clash-compatible HTTP API SHALL remain disabled unless enabled by the model, SHALL require the model's static bearer token, MUST accept connections solely from the LAN zone, and SHALL restrict CORS strictly to configured `https://<host>` origins. When its web UI is enabled, `sing-box` SHALL serve the local dashboard preinstalled in firmware without downloading or auto-updating external UI assets.

#### Scenario: API enabled with a token
- **WHEN** a model enabling `sing-box`'s API with a static token is applied
- **THEN** authenticated LAN API calls return `sing-box`'s version while unauthenticated calls fail with `401`

#### Scenario: The dashboard from the firmware
- **WHEN** a model enabling `sing-box`'s API and web dashboard is applied
- **THEN** LAN browsers receive the firmware-bundled dashboard files and `sing-box` initiates zero external UI downloads

#### Scenario: A page under an allowed host
- **WHEN** cross-origin browser requests call `sing-box`'s API from an allowed HTTPS host versus an unauthorized third-party origin
- **THEN** CORS permits the allowed origin and blocks the unauthorized origin

#### Scenario: API from outside the LAN
- **WHEN** `sing-box`'s API is enabled and requests arrive from WAN or `podman0`
- **THEN** the firewall blocks those requests while permitting normal traffic elsewhere

### Requirement: honk's netfilter hook outlives firewall reloads
`honk`'s standalone `nftables` table SHALL survive `fw4` firewall reloads intact while `honk` runs and be deleted cleanly when `honk` stops. Although `fw4` reloads flush packets transiently queued in `nfqueue` awaiting verdict, `honk` SHALL remain running and continue classifying subsequent packets without crashing.

#### Scenario: Reload the firewall
- **WHEN** `fw4` reloads while `honk` is running
- **THEN** `honk`'s `nftables` table and rules remain intact

#### Scenario: Reload the firewall while flows wait for honk
- **WHEN** `fw4` reloads repeatedly while bursty new UDP flows are queued awaiting `honk`'s classification verdict
- **THEN** `honk`'s PID survives uninterrupted and subsequent direct UDP flows forward normally once queued packets drain

#### Scenario: Stop the proxy after a reload
- **WHEN** `honk` is stopped after one or more `fw4` reloads
- **THEN** `honk`'s `nftables` table is completely removed

### Requirement: sing-box leaves the firewall alone
`sing-box` MUST neither write `/etc/nftables.d` fragments nor reload `fw4` when starting, stopping, or restarting. Firmware-shipped `fw4` hooks SHALL authorize TUN forwarding/input and redirected LAN-side proxy traffic regardless of per-zone input policies, while `sing-box`'s own `nftables` table SHALL survive `fw4` reloads intact while `sing-box` runs.

#### Scenario: Restart sing-box
- **WHEN** `sing-box` restarts
- **THEN** `fw4` input-chain rule handles remain unchanged, `/etc/nftables.d` stays empty, and firmware `fw4` rules accept TUN ingress traffic

#### Scenario: Reload the firewall while sing-box runs
- **WHEN** `fw4` reloads while `sing-box` is running
- **THEN** `sing-box`'s `nftables` table remains intact and LAN traffic to proxied hosts continues traversing the proxy node

### Requirement: Multipath TCP clients do not wait for sing-box
`sing-box`'s datapath SHALL strip or downgrade MPTCP `MP_CAPABLE` options on initial SYN packets from bound LAN-side clients so connections establish immediately as standard TCP without waiting for client MPTCP fallback timeouts.

#### Scenario: A Multipath TCP connection to a proxied target
- **WHEN** an MPTCP-enabled LAN client connects to a proxied destination
- **THEN** the connection completes within 2 seconds (ahead of client MPTCP fallback) and egresses via the proxy node

### Requirement: honk withstands a stream of new flows
Under sustained bursts of new flows exceeding userspace verdict throughput, `honk` SHALL shed excess undecidable packets cleanly by dropping them without crashing, panicking, or wedging subsequent flow classification.

#### Scenario: New UDP flows faster than honk decides them
- **WHEN** new unclassified UDP flows arrive at 200 flows/second continuously for 3 minutes
- **THEN** `honk`'s PID remains alive throughout and new direct UDP flows classify and forward normally afterward

### Requirement: No other listeners
Within the router's root network namespace, proxy backends SHALL expose zero listening sockets beyond the `127.0.0.1` DNS listener and (when enabled) the LAN-restricted HTTP API—plus, for `sing-box`, its TUN stack endpoints and local TPROXY/redirect ports (whose `nftables` input guard rejects direct non-redirected packets).

#### Scenario: Inspect honk's sockets
- **WHEN** root-namespace listening sockets are listed while `honk` runs with its native API disabled
- **THEN** `honk`'s sole root-namespace listener is DNS on `127.0.0.1`

#### Scenario: Inspect sing-box's sockets
- **WHEN** root-namespace listening sockets are listed while `sing-box` runs with its API disabled
- **THEN** `sing-box` listens strictly on `127.0.0.1` DNS, its TUN addresses, and its local redirect ports protected against non-redirected connections

### Requirement: honk with its datapath's capabilities alone
`honk` SHALL run as UID `0` restricted strictly to the Linux capabilities its datapath requires (`CAP_BPF`, `CAP_PERFMON`, `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE`, and `CAP_SYS_ADMIN` for netns mounts) across effective, permitted, and bounding sets, with `no_new_privs` enforced.

#### Scenario: Inspect honk's privileges
- **WHEN** `/proc/<pid>/status` of a running `honk` instance is inspected
- **THEN** effective, permitted, and bounding capability masks contain exclusively those six capabilities and `NoNewPrivs` equals `1`

### Requirement: sing-box with its datapath's capabilities alone
`sing-box` and its `procd` startup wrapper SHALL execute under the dedicated non-root `sing-box` user account holding strictly `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE`, `CAP_SYS_PTRACE`, and `CAP_DAC_READ_SEARCH` (for `/proc` process-rule attribution) across effective, permitted, bounding, and ambient sets, with `no_new_privs` enforced.

#### Scenario: Inspect sing-box's privileges
- **WHEN** `/proc/<pid>/status` of `sing-box` and its wrapper is inspected
- **THEN** both run as user `sing-box` with strictly those five capabilities across effective, permitted, bounding, and ambient sets and `NoNewPrivs` set to `1`

### Requirement: A client never gets a connection its target has closed
Backends MAY speculatively pre-connect upstream streams ahead of client requests, and MAY hand off a pre-established stream carrying initial server-first greeting bytes if still open; however, any speculative connection already closed by the remote target MUST be discarded and redialed fresh rather than delivering stale pre-close bytes to a new client socket.

#### Scenario: Connect repeatedly to a target that answers and closes
- **WHEN** a LAN client connects repeatedly a few seconds apart to a proxied server that immediately writes a timestamped greeting and closes the socket
- **THEN** every response read by the client carries a timestamp generated within 1 second of that client connection
