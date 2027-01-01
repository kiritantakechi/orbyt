# services/vpn Specification

## Purpose
Define in-kernel WireGuard and `nftables`-backed Tailscale VPN integration: bidirectional LAN/VPN routing and local DNS access, least-privilege `tailscaled` sandboxing, transparent-proxy rule splitting, non-overlapping packet-mark registration, and full LuCI Tailscale management.

## Requirements

### Requirement: WireGuard remote access
Firmware SHALL include in-kernel WireGuard so authenticated remote peers can access LAN hosts and resolve local `.internal` plus external DNS names via the router's tunnel IP while remaining blocked from LAN-only router services (such as SMB). Shipped images MUST NOT contain preset WireGuard private keys or peer definitions.

#### Scenario: Remote device connects
- **WHEN** an authorized remote WireGuard peer establishes a tunnel to the router
- **THEN** it reaches LAN hosts normally while connections to LAN-restricted router services (such as SMB port `445`) are rejected

#### Scenario: Remote device resolves a LAN name
- **WHEN** a connected WireGuard peer queries `dnsmasq` at the router's WireGuard tunnel IP for a LAN host's `.internal` name
- **THEN** `dnsmasq` returns that host's LAN IP address

### Requirement: Tailscale networking
Firmware SHALL include Tailscale configured in `nftables` firewall mode, supporting LAN subnet-route advertisement and answering tailnet peers' DNS queries (including local `.internal` hostnames) at the router's LAN IP. Shipped images MUST NOT embed preset Tailscale authentication keys or state.

#### Scenario: Reach the LAN via subnet route
- **WHEN** a remote tailnet peer connects to a LAN host via the router's advertised LAN subnet route
- **THEN** the connection reaches the LAN host through the router

#### Scenario: Resolve a LAN name through the subnet route
- **WHEN** a remote tailnet peer queries the router's LAN IP across the advertised subnet route for a LAN host's name
- **THEN** `dnsmasq` returns that LAN host's IP address

### Requirement: The LAN reaches the VPNs' devices
LAN hosts SHALL be able to initiate both TCP and UDP connections through the router to connected WireGuard peers at their tunnel IPs and to remote tailnet peers at their Tailscale IPs, symmetric with inbound VPN-to-LAN access.

#### Scenario: LAN host reaches a WireGuard device
- **WHEN** a LAN host initiates both a TCP connection and a UDP exchange to a connected WireGuard peer's tunnel IP
- **THEN** both TCP and UDP flows reach the WireGuard peer and return replies

#### Scenario: LAN host reaches a tailnet device
- **WHEN** a LAN host initiates both a TCP connection and a UDP exchange to a remote peer's Tailscale IP
- **THEN** both TCP and UDP flows reach the tailnet peer and return replies

### Requirement: tailscaled with a VPN's capabilities alone
`tailscaled` SHALL run as UID `0` restricted strictly to `CAP_NET_ADMIN`, `CAP_NET_RAW`, and `CAP_NET_BIND_SERVICE` across effective, permitted, and bounding capability sets, with `no_new_privs` enabled.

#### Scenario: Inspect tailscaled's privileges
- **WHEN** `/proc/<pid>/status` of `tailscaled` is inspected while logged into a tailnet advertising the LAN subnet
- **THEN** effective, permitted, and bounding capability masks contain strictly `CAP_NET_ADMIN`, `CAP_NET_RAW`, and `CAP_NET_BIND_SERVICE`, and `NoNewPrivs` equals `1`

### Requirement: Peer Relay for the tailnet
The router SHALL offer `tailscaled`'s UDP Peer Relay to its tailnet on a configurable port with optional static endpoints, disabled by default. `fw4` SHALL admit the port on WAN exactly while `tailscaled` listens on it, whatever set, moved, or stopped the relay, a reboot included.

#### Scenario: Enabled and disabled from the page
- **WHEN** an administrator sets a Peer Relay port and a static endpoint in LuCI on a connected node, reloads the firewall, and later clears the port
- **THEN** `tailscaled` takes both settings and WAN admits the port, still after the reload, until it is cleared

#### Scenario: Moved and restarted by other hands
- **WHEN** `tailscale set` gives a relay another port, and `tailscaled` is then stopped and started
- **THEN** WAN admits the new port in place of the old one, no port while `tailscaled` is stopped, and the new port again afterwards

### Requirement: DERP server for the tailnet
The firmware SHALL ship `derper` as a DERP and STUN server, disabled by default and admitting only the peers of the router's node unless configured otherwise. It SHALL serve an ACME certificate that covers its hostname as soon as one is issued or renewed, and otherwise a self-signed ECDSA P-384 one that stays the same for good, for clients to pin. `fw4` SHALL admit its ports on WAN exactly while it is enabled.

#### Scenario: The relays of a fresh install
- **WHEN** a freshly flashed router boots with default configuration
- **THEN** `derper` does not run, client verification is on, and WAN admits no port for a relay

#### Scenario: Reached by the WAN's address
- **WHEN** an administrator enables the DERP server without a hostname, reloads the firewall, and restarts the server
- **THEN** clients on the internet reach DERP over TLS and STUN at the WAN's address, and the certificate that never expires is the one whose fingerprint the DERP map entry pins, before and after the restart

#### Scenario: Reached by a hostname
- **WHEN** an ACME certificate for the DERP server's hostname is issued while the server serves a self-signed one
- **THEN** clients on the internet get the ACME certificate, and the DERP map entry names the hostname alone, without addresses or a fingerprint

### Requirement: derper with a relay's capabilities alone
`derper` SHALL run as the unprivileged user `derper` restricted strictly to `CAP_NET_BIND_SERVICE` across effective, permitted, bounding, and ambient capability sets, with `no_new_privs` enabled and its keys readable but not writable.

#### Scenario: Inspect derper's privileges
- **WHEN** `/proc/<pid>/status` of a running `derper` and the modes of its keys are inspected
- **THEN** every UID is `derper`'s, the capability sets hold `CAP_NET_BIND_SERVICE` alone, `NoNewPrivs` is `1`, and the keys belong to `root` with mode `0640`

### Requirement: Relay ports of their own
A relay SHALL be refused a port that another program on the router or the other relay listens on, or that lies in `einat`'s port range, naming the holder and leaving the settings and the WAN as they are. The page SHALL refuse one port for both relays before it applies anything.

#### Scenario: The DERP server on a held port
- **WHEN** an administrator enables the DERP server with a TCP or STUN port that a router service listens on or that `einat` maps
- **THEN** the answer names the holder, `derper` does not start, and neither its settings nor the WAN's ports change

#### Scenario: Peer Relay on a held port
- **WHEN** an administrator gives Peer Relay a port held by a router service, `einat`, or the DERP server's STUN, or gives STUN the port of Peer Relay
- **THEN** the answer names the holder, and neither the settings nor the WAN's ports change

#### Scenario: One port for both relays on the page
- **WHEN** an administrator enters STUN's port for Peer Relay on the page and applies it, and then a port of its own together with another name for the DERP server's region
- **THEN** the page refuses the first, and applies the second as the two settings that changed

### Requirement: Relation to the transparent proxy
Traffic ingressing via `tailscale0` (exit-node traffic) or `wg0` SHALL undergo transparent-proxy rule splitting identically to LAN traffic under either proxy backend. Connections between the VPNs, the LAN, and the router SHALL stay with kernel routing and the firewall whatever the rules say.

#### Scenario: Tailnet device reaches a proxied target
- **WHEN** a remote tailnet peer routes internet traffic through this router as an exit node toward a proxied destination
- **THEN** the flow egresses through the configured proxy node

#### Scenario: WireGuard device reaches the internet
- **WHEN** a WireGuard peer routes traffic through `wg0` toward both a proxied target and a `direct` target
- **THEN** the proxied target observes the proxy node's egress IP while the `direct` target observes the router's WAN IP

#### Scenario: A direct domain named to a private address
- **WHEN** a rule sends a domain `direct` and that domain is requested by a LAN client at a WireGuard and a tailnet peer's address, and by both peers at a LAN host's and the router's address
- **THEN** the LAN client and the peers reach each other, and the router refuses the peers as it does without a proxy

### Requirement: Mark bit registration
Packet-mark bits used by Tailscale SHALL be registered in `config/marks.tsv` with zero bitmask overlap against any other firmware component.

#### Scenario: Check the allocation table
- **WHEN** the static packet-mark allocation check runs
- **THEN** `config/marks.tsv` includes a conflict-free Tailscale allocation and the check passes

### Requirement: Tailscale's state in the web interface
LuCI's Tailscale page SHALL display authentication and connection status, node hostname, Tailscale IPs, advertised subnet routes and exit-node status (alongside control-plane approval state for each), and connected tailnet peers with their IPs, online status, and direct, Peer Relay, or DERP path.

#### Scenario: A node not logged in
- **WHEN** an authenticated administrator opens the LuCI Tailscale page on an unauthenticated router
- **THEN** the page reports the node logged out with default settings and offers the LAN subnet for route advertisement

#### Scenario: A node logged in
- **WHEN** an administrator opens the LuCI Tailscale page on an authenticated node with an online peer and control-approved LAN subnet and exit-node advertisements
- **THEN** the page displays the node's Tailscale IPs, approved LAN route and exit-node status, and the online peer

### Requirement: Tailscale from the web interface
LuCI SHALL allow administrators to authenticate Tailscale (via interactive admin-approval URL or one-time auth key against default or custom control servers), log out, disconnect/reconnect, and update hostname, advertised subnet routes, exit-node offer, `accept-routes`, and Peer Relay settings. Web logins, finished or not, SHALL preserve existing node and Peer Relay settings and MUST NOT write auth keys to command lines, logs, or files. Settings the page does not name SHALL stay as they are.

#### Scenario: Logged in and out from the page
- **WHEN** an administrator logs in from LuCI first via an interactive login URL, logs out, and logs back in using an auth key
- **THEN** both logins join the tailnet preserving node and Peer Relay settings, logout leaves cleanly, and the auth key does not appear in logs

#### Scenario: A login given up for another
- **WHEN** an administrator requests a login URL that nobody opens and then logs in using an auth key
- **THEN** the node joins the tailnet with the node and Peer Relay settings it had before the first login

#### Scenario: Settings from the page
- **WHEN** an administrator updates the node hostname and `accept-routes` in LuCI, then submits `0.0.0.0/0` as a subnet route or an invalid non-DNS hostname label
- **THEN** the valid settings apply and the others stay, while default-route advertisements and invalid DNS labels are rejected

#### Scenario: Disconnected and connected from the page
- **WHEN** an administrator disconnects an authenticated Tailscale node from LuCI and subsequently reconnects it
- **THEN** tailnet peers cannot reach the router while disconnected and regain reachability upon reconnect without re-authenticating

### Requirement: The relays on Tailscale's page
LuCI's Tailscale page SHALL display Peer Relay and the DERP server side by side with their ports and endpoints, report each as on only while peers can use it, and otherwise say what keeps them from it. For the tailnet's control server it SHALL offer the DERP map entry and the policy grant for Peer Relay, with buttons that copy them.

#### Scenario: What the tailnet's control server is to know
- **WHEN** an administrator opens the page while the DERP server and Peer Relay serve, in a desktop or a phone window
- **THEN** the page offers the DERP map entry as Tailscale JSON and as Headscale YAML and the policy grant for the router's Peer Relay, and copies them at the press of a button

#### Scenario: A relay out of the peers' reach
- **WHEN** a relay that is set up does not run, the node is not connected to a tailnet, or a DERP server without a hostname is on a WAN that has no public address
- **THEN** the page says so instead of reporting the relay as on
