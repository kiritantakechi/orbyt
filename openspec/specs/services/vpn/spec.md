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
LuCI's Tailscale page SHALL display authentication and connection status, node hostname, Tailscale IPs, advertised subnet routes and exit-node status (alongside control-plane approval state for each), and connected tailnet peers with their IPs, online status, and direct/DERP path.

#### Scenario: A node not logged in
- **WHEN** an authenticated administrator opens the LuCI Tailscale page on an unauthenticated router
- **THEN** the page reports the node logged out with default settings and offers the LAN subnet for route advertisement

#### Scenario: A node logged in
- **WHEN** an administrator opens the LuCI Tailscale page on an authenticated node with an online peer and control-approved LAN subnet and exit-node advertisements
- **THEN** the page displays the node's Tailscale IPs, approved LAN route and exit-node status, and the online peer

### Requirement: Tailscale from the web interface
LuCI SHALL allow administrators to authenticate Tailscale (via interactive admin-approval URL or one-time auth key against default or custom control servers), log out, disconnect/reconnect, and update hostname, advertised subnet routes, exit-node offer, and `accept-routes`. Web logins SHALL preserve existing node settings and MUST NOT pass auth keys on command lines, log them, or leave key files on disk.

#### Scenario: Logged in and out from the page
- **WHEN** an administrator logs in from LuCI first via an interactive login URL, logs out, and logs back in using an auth key
- **THEN** both logins join the tailnet preserving node settings, logout leaves cleanly, and the auth key neither persists on disk nor appears in logs

#### Scenario: Settings from the page
- **WHEN** an administrator updates the node hostname and `accept-routes` in LuCI, then submits `0.0.0.0/0` as a subnet route or an invalid non-DNS hostname label
- **THEN** valid settings apply while default-route advertisements and invalid DNS labels are rejected

#### Scenario: Disconnected and connected from the page
- **WHEN** an administrator disconnects an authenticated Tailscale node from LuCI and subsequently reconnects it
- **THEN** tailnet peers cannot reach the router while disconnected and regain reachability upon reconnect without re-authenticating
