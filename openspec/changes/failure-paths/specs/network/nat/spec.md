# Spec Delta

## MODIFIED Requirements

### Requirement: Fall back to masquerade when einat stops
Kernel masquerade SHALL translate the LAN's TCP, UDP and ICMP wherever einat does not: on einat's interface as soon as einat has ended, however it ended and without a reload of the firewall, and on every other interface of the WAN zone at any time. The rule that accepts inbound new connections by mark SHALL take effect only while einat runs. einat SHALL be started again however often it ends.

#### Scenario: Stop einat
- **WHEN** a LAN client accesses external networks after the einat service is stopped
- **THEN** access succeeds, translation is done by masquerade instead, and inbound new connections are no longer accepted

#### Scenario: einat killed
- **WHEN** einat is killed
- **THEN** what kept the LAN's traffic from masquerade is gone before procd starts einat again, and full-cone translation is back once it has

#### Scenario: Another WAN interface
- **WHEN** einat runs for an interface other than the one the WAN uses, as with a WAN on DHCP, and a LAN client accesses external networks
- **THEN** access succeeds, translated by masquerade

#### Scenario: The firewall stopped and started
- **WHEN** an administrator stops the firewall and starts it again while einat runs
- **THEN** einat goes on translating the LAN's traffic, which skips masquerade as before

### Requirement: Register a health check
einat SHALL register a check with the health check. While einat starts at boot, the check passes only when the einat process is running and, if the WAN interface is connected, einat is attached to it and what it translates skips masquerade. A WAN interface that is missing or not yet connected (for example, while PPPoE is still logging in) MUST NOT cause the check to fail. Otherwise the check passes.

#### Scenario: PPPoE not yet connected
- **WHEN** the health check runs while einat is running but the pppoe-wan interface does not exist yet
- **THEN** the einat check passes

#### Scenario: einat turned off
- **WHEN** einat is stopped and its service disabled, or its configuration turns it off
- **THEN** the einat check passes
