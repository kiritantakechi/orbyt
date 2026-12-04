# Spec Delta

## ADDED Requirements

### Requirement: Tailscale's state in the web interface
The web interface SHALL show Tailscale's state: whether the node is logged in and connected, its name, addresses, the routes it advertises and whether it offers itself as an exit node, each with the tailnet's approval, and each peer with its addresses, whether it is online and how it is reached.

#### Scenario: A node not logged in
- **WHEN** a logged-in administrator opens Tailscale's page on a node that is not logged in
- **THEN** it says that the node is not logged in, with Tailscale's default settings, and offers the LAN as a route to advertise

#### Scenario: A node logged in
- **WHEN** a logged-in administrator opens Tailscale's page on a node logged in to a tailnet with a peer, advertising the LAN and an exit node that the tailnet's administrator approved
- **THEN** it shows the node's addresses, the LAN route and the exit node, both approved, and the peer online

### Requirement: Tailscale from the web interface
The web interface SHALL log the node in, through a link that the tailnet's administrator opens or with an auth key, to Tailscale's control server or another one; log it out; disconnect and connect it; and change its name, the routes it advertises, its exit node offer and whether it accepts other nodes' routes. A login from the page SHALL keep the node's settings, and MUST NOT put the auth key on a command line or in the log, or leave it in a file.

#### Scenario: Logged in and out from the page
- **WHEN** an administrator logs a node in from the page through a link, which the tailnet's administrator opens, logs it out, and logs it in again with an auth key
- **THEN** the node joins the tailnet each time with the settings it had, leaves it at the logout, and the key is in no file afterwards and never in the log

#### Scenario: Settings from the page
- **WHEN** an administrator changes the node's name and its acceptance of other nodes' routes from the page, and then gives a default route or a name that is no DNS label
- **THEN** Tailscale takes the change, and refuses the route and the name

#### Scenario: Disconnected and connected from the page
- **WHEN** an administrator disconnects a logged-in node from the page, then connects it again
- **THEN** its peers no longer reach it while it is disconnected, and reach it again once it is connected, logged in throughout
