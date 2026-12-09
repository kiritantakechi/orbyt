# Spec Delta

## MODIFIED Requirements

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
