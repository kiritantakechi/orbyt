# Spec Delta

## MODIFIED Requirements

### Requirement: Containers behind the transparent proxy
Traffic traversing `podman0` SHALL be split by transparent-proxy routing rules identically to LAN traffic under either proxy backend, no rule SHALL open a private address or the router to a container that the firewall keeps from it, and proxy startups and restarts MUST leave Podman's registered container network-namespace mounts undisturbed.

#### Scenario: Container reaches a proxied target
- **WHEN** a running container connects to an external address matched by a proxy rule
- **THEN** the flow egresses through the configured upstream proxy node

#### Scenario: The proxy restarts beside the Pods
- **WHEN** the active proxy backend restarts while Pods (started either before or during proxy execution) are running
- **THEN** Podman's registered netns bind mounts remain intact

#### Scenario: A container names a direct domain to a private address
- **WHEN** a rule sends a domain `direct` and a container requests that domain at a LAN host's address and at each address of the router
- **THEN** no request is answered, while the same request at an internet address is
