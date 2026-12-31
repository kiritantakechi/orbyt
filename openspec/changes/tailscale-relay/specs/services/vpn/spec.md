# Spec Delta

## MODIFIED Requirements

### Requirement: Tailscale's state in the web interface
LuCI's Tailscale page SHALL display node login and connection status, hostname, Tailscale IPs, advertised subnet routes and exit-node approval, peer-relay configuration, connected peers with their IPs, online state, and direct/peer-relay/DERP path, plus local DERP server state, TLS certificate mode/fingerprint, and copyable Tailscale JSON and Headscale YAML snippets.

#### Scenario: A node not logged in
- **WHEN** an authenticated administrator opens the LuCI Tailscale page on an unauthenticated router
- **THEN** the page reports the node logged out with default node and peer-relay settings, disabled DERP status, and the LAN subnet offered for route advertisement

#### Scenario: A node logged in
- **WHEN** an administrator opens the LuCI Tailscale page on an authenticated node with an online peer and control-approved LAN subnet and exit-node advertisements
- **THEN** the page displays the node's Tailscale IPs, approved LAN route and exit-node status, peer-relay and DERP status (with copyable Tailscale and Headscale snippets when DERP is active), and the online peer's active path

### Requirement: Tailscale from the web interface
LuCI SHALL allow administrators to log Tailscale in (via interactive approval URL or auth key against default or custom control servers), log out, disconnect/reconnect, and update hostname, subnet routes, exit-node offer, `accept-routes`, and peer-relay settings. Web logins SHALL preserve node and peer-relay settings and MUST NOT pass auth keys in `argv`, log them, or leave key files on disk.

#### Scenario: Logged in and out from the page
- **WHEN** an administrator logs in from LuCI first via an interactive login URL, logs out, and logs back in using an auth key while node and peer-relay settings are configured
- **THEN** both logins join the tailnet preserving node and peer-relay settings, logout leaves cleanly, and the auth key neither persists on disk nor appears in logs

#### Scenario: Settings from the page
- **WHEN** an administrator updates the node hostname and `accept-routes` in LuCI, then submits `0.0.0.0/0` as a subnet route or an invalid non-DNS hostname label
- **THEN** valid settings apply while default-route advertisements and invalid DNS labels are rejected

#### Scenario: Disconnected and connected from the page
- **WHEN** an administrator disconnects an authenticated Tailscale node from LuCI and subsequently reconnects it
- **THEN** tailnet peers cannot reach the router while disconnected and regain reachability upon reconnect without re-authenticating

## ADDED Requirements

### Requirement: Tailscale peer relay
LuCI SHALL configure Tailscale's UDP peer relay port and optional static endpoints via `tailscale set`, opening the UDP port in `fw4`'s dynamic `@tailscale_relay_udp` WAN set without reloading `fw4` only while the node is authenticated and running, and rejecting ports that collide with router listeners, active DERP STUN, or `einat`'s full-cone NAT range.

#### Scenario: Enable and clear peer relay from the page
- **WHEN** an administrator configures a valid peer-relay UDP port (and optional static endpoints) on an authenticated node and later clears the port
- **THEN** `tailscale` enables the UDP peer relay and `@tailscale_relay_udp` admits the port on WAN while configured, and clearing or disconnecting/logging out removes the port from `@tailscale_relay_udp`

#### Scenario: Reject a conflicting peer relay port
- **WHEN** an administrator submits a peer-relay UDP port overlapping a router service port, active DERP STUN, or `einat`'s configured port range
- **THEN** the backend rejects the update without modifying `tailscale` settings or opening the port in `@tailscale_relay_udp`

### Requirement: Tailscale DERP relay
Firmware SHALL ship a native `derper` relay (disabled by default, `--verify-clients` enabled, proxy-bypassed) with Dual-Mode manual TLS—preferring matching `/etc/ssl/acme/` exact or wildcard certificates with automatic `acme.issue`/`acme.renew` reload, or persisting a 397-day ECDSA P-384 self-signed certificate—and atomic `@tailscale_relay_tcp`/`@tailscale_relay_udp` WAN set reconciliation.

#### Scenario: DERP ships disabled with empty firewall sets
- **WHEN** a freshly flashed router boots with default configuration
- **THEN** `derper` is disabled and stopped, and `fw4` sets `@tailscale_relay_tcp` and `@tailscale_relay_udp` exist and are empty

#### Scenario: Self-signed DERP serves TLS with fingerprint pinning
- **WHEN** an administrator enables DERP without a matching ACME certificate
- **THEN** `derper` serves TLS using a persisted ECDSA P-384 self-signed certificate, opens the configured DERP TCP (and optional STUN UDP) ports in `@tailscale_relay_tcp`/`@tailscale_relay_udp`, and exposes Tailscale/Headscale snippets carrying the live WAN IPs and `sha256-raw:` certificate digest

#### Scenario: ACME certificate replaces self-signed DERP automatically
- **WHEN** a matching exact or wildcard certificate exists in `/etc/ssl/acme/` (or `acme.issue`/`acme.renew` fires after DERP starts self-signed)
- **THEN** `derper` stages and serves the ACME certificate automatically and omits `sha256-raw:` pinning from generated snippets

#### Scenario: Reject a conflicting DERP port
- **WHEN** an administrator enables or updates DERP with a TCP or STUN UDP port overlapping a router listener, active peer relay, or `einat`'s port range
- **THEN** validation rejects the configuration without starting `derper` on the conflicting port or adding it to `@tailscale_relay_tcp`/`@tailscale_relay_udp`

### Requirement: derper with a relay's capabilities alone
`derper` SHALL run as the dedicated unprivileged `derper` user and group restricted strictly to `CAP_NET_BIND_SERVICE` across effective, permitted, bounding, and ambient capability sets, with `no_new_privs` enabled.

#### Scenario: Inspect derper's privileges
- **WHEN** `/proc/<pid>/status` of a running `derper` instance is inspected
- **THEN** real, effective, saved, and filesystem UIDs/GIDs belong to non-root `derper`, effective, permitted, bounding, and ambient capability masks contain strictly `CAP_NET_BIND_SERVICE`, and `NoNewPrivs` equals `1`
