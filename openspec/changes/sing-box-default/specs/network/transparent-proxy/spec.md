# Spec Delta

## MODIFIED Requirements

### Requirement: sing-box leaves the firewall alone
sing-box SHALL neither write the firewall's rules nor reload the firewall, as it starts, stops or restarts: the firmware's own rules SHALL let in and through the TUN's traffic, and in the connections sing-box's table redirects to the router from each device of the LAN side, whatever else the device's zone may reach. sing-box's table SHALL stay in place, unchanged, through every reload of the firewall while sing-box runs.

#### Scenario: Restart sing-box
- **WHEN** sing-box restarts
- **THEN** the firewall's input chain keeps its rules, by their handles, `/etc/nftables.d` holds nothing, and the firmware's rule accepts what comes in from the TUN

#### Scenario: Reload the firewall while sing-box runs
- **WHEN** sing-box runs and the firewall reloads
- **THEN** sing-box's table is still there with the same rules, and the LAN's traffic to a proxied target leaves through the proxy node
