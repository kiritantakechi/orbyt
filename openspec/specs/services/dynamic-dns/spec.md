# services/dynamic-dns Specification

## Purpose

Defines how the router keeps its WAN addresses in DNS at Cloudflare: the records it updates and when, the secrecy of the API token it updates them with, a changed configuration taking effect, the image starting with no service, and the service in the web interface.

## Requirements

### Requirement: The WAN's addresses in DNS
For each enabled dynamic DNS service, the router SHALL keep the service's record at Cloudflare on the WAN's current address: an A record on the WAN's IPv4 address, an AAAA record on its global IPv6 address.

#### Scenario: Records after dialing in
- **WHEN** the router dials in with an IPv4 and an IPv6 service enabled
- **THEN** the A record holds the WAN's IPv4 address and the AAAA record its global IPv6 address, and both services keep running

### Requirement: No service until configured
The image SHALL start with no dynamic DNS service, on a fresh install and after an upgrade that brings dynamic DNS: the examples its package ships SHALL be gone, and a service the operator configured SHALL stay.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted
- **THEN** its dynamic DNS configuration holds no service

#### Scenario: An upgrade that brings dynamic DNS
- **WHEN** a router upgrades to the first image with dynamic DNS, or to a later one with a service of its own configured under an example's name
- **THEN** the package's examples are gone, and the configured service is kept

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

### Requirement: The API token kept secret
The image SHALL carry no Cloudflare API token. On the router the token SHALL be readable by root alone, and it MUST NOT appear in any process's arguments, in the system log or in the service's own log, at any of the service's log levels.

#### Scenario: Readable by root alone
- **WHEN** a service with its token has been configured
- **THEN** the file holding the token is root's and readable by root alone

#### Scenario: No process's arguments
- **WHEN** a service updates its record, logging as it does
- **THEN** no process the update starts has the token among its arguments, none has it while the request to Cloudflare waits for its answer, and the request carries it

#### Scenario: Not in the logs
- **WHEN** a service has updated its record with its log at the most detailed level
- **THEN** neither the system log nor the service's log holds the token

### Requirement: A changed configuration takes effect
A change to a dynamic DNS service's configuration, saved and applied as LuCI and the configuration push apply it (a reload, not a restart), SHALL take effect: the services SHALL run on the new configuration.

#### Scenario: A new token
- **WHEN** a service's token is changed and the configuration reloaded
- **THEN** the service's next requests carry the new token

### Requirement: Dynamic DNS in the web interface
The web interface SHALL offer the dynamic DNS services under Services, in Simplified Chinese when that is the interface's language, with each configured service's state.

#### Scenario: The services' state
- **WHEN** the page's backend is asked for the services' state
- **THEN** it lists each configured service, the enabled one with the address its record holds, and the page is in the menu under Services, with its Simplified Chinese strings
