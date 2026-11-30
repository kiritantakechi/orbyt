# Spec Delta

## MODIFIED Requirements

### Requirement: Updates when the address changes
The router SHALL update a service's record when the WAN interface comes up and when its address changes, without waiting for the service's check interval, whether or not the interface's going down reached the router's hotplug scripts before its coming up. It SHALL read the address the record holds from Cloudflare's API rather than from DNS, and SHALL NOT write a record that already holds the current address.

#### Scenario: A new address after a redial
- **WHEN** the session ends and the router dials in anew with another IPv4 address
- **THEN** the A record holds the new address within two minutes of the WAN coming up, long before the service's next check, and the IPv6 service still runs

#### Scenario: An ifup with no ifdown before it
- **WHEN** the WAN's coming up reaches the hotplug scripts with no going down before it, while the A service waits for its next check and its record holds another address than the WAN's
- **THEN** the A record is written within two minutes, long before the service's next check, and the IPv6 service's updater runs on as it was

#### Scenario: A record already current
- **WHEN** the service starts again while its record holds the WAN's address
- **THEN** the router reads the record and writes nothing
