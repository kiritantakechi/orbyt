# Spec Delta

## ADDED Requirements

### Requirement: No ruleset, no way in
When nftables refuses the firewall's ruleset and none is loaded yet, as at a boot, the router SHALL load a fallback that forwards nothing and accepts new connections only from zones whose input policy accepts them, so neither the router nor a LAN host is open to the WAN. The LAN SHALL still reach the router to repair the configuration.

#### Scenario: The firewall's rules fail to load
- **WHEN** the firewall starts as at a boot with a configuration nftables refuses, and an internet host connects to the router's web server and to a LAN host's global IPv6 address
- **THEN** neither connection is accepted, no LAN client reaches the internet, and LAN clients still reach the router
