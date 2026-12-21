# Spec Delta

## REMOVED Requirements

### Requirement: Container traffic uses the transparent proxy
**Reason**: It names honk, one of the proxy's two backends, as the proxy (sing-box-default D3).
**Migration**: "Containers behind the transparent proxy", below, holds for either backend.

## ADDED Requirements

### Requirement: Containers behind the transparent proxy
Traffic on the container bridge SHALL be split by the proxy according to the rules, the same as LAN traffic, whichever backend runs it. The proxy SHALL leave the containers' network namespaces where podman registered them.

#### Scenario: Container reaches a proxied target
- **WHEN** a container accesses a target that the rules send through the proxy
- **THEN** the traffic leaves through the proxy node

#### Scenario: The proxy restarts beside the Pods
- **WHEN** the proxy restarts while the Pods run, with a Pod's network namespace registered before the proxy started or while it ran
- **THEN** the namespace stays where podman registered it
