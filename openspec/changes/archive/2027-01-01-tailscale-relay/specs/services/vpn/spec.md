# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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

### Requirement: The relays on Tailscale's page
LuCI's Tailscale page SHALL display Peer Relay and the DERP server side by side with their ports and endpoints, report each as on only while peers can use it, and otherwise say what keeps them from it. For the tailnet's control server it SHALL offer the DERP map entry and the policy grant for Peer Relay, with buttons that copy them.

#### Scenario: What the tailnet's control server is to know
- **WHEN** an administrator opens the page while the DERP server and Peer Relay serve, in a desktop or a phone window
- **THEN** the page offers the DERP map entry as Tailscale JSON and as Headscale YAML and the policy grant for the router's Peer Relay, and copies them at the press of a button

#### Scenario: A relay out of the peers' reach
- **WHEN** a relay that is set up does not run, the node is not connected to a tailnet, or a DERP server without a hostname is on a WAN that has no public address
- **THEN** the page says so instead of reporting the relay as on

### Requirement: derper with a relay's capabilities alone
`derper` SHALL run as the unprivileged user `derper` restricted strictly to `CAP_NET_BIND_SERVICE` across effective, permitted, bounding, and ambient capability sets, with `no_new_privs` enabled and its keys readable but not writable.

#### Scenario: Inspect derper's privileges
- **WHEN** `/proc/<pid>/status` of a running `derper` and the modes of its keys are inspected
- **THEN** every UID is `derper`'s, the capability sets hold `CAP_NET_BIND_SERVICE` alone, `NoNewPrivs` is `1`, and the keys belong to `root` with mode `0640`
