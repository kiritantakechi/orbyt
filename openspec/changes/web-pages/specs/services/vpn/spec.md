# Spec Delta

## ADDED Requirements

### Requirement: Tailscale's state in the web interface
The web interface SHALL show Tailscale's state: whether the node is logged in, its name, addresses and advertised routes, and each peer with its addresses, whether it is online and how it is reached. The page MUST NOT log in, log out or change Tailscale's settings: the configuration push owns them.

#### Scenario: A node logged in
- **WHEN** a logged-in administrator opens Tailscale's page on a node logged in to a tailnet with a peer
- **THEN** it shows the node's addresses and advertised route, and the peer online

#### Scenario: A node not logged in
- **WHEN** a logged-in administrator opens Tailscale's page on a node that is not logged in
- **THEN** it says that the node is not logged in, and that the configuration push logs it in
