# Spec Delta

## MODIFIED Requirements

### Requirement: Fall back to direct when stopped
When the backend stops or ends, what its datapath set up in the kernel SHALL be removed, and the traffic of the LAN and of the router SHALL fall back to direct forwarding by the kernel until the backend runs again. A stop of its service SHALL return once the backend and its datapath are gone, and a backend that ended by itself SHALL be started again however often it does.

#### Scenario: Stop the proxy
- **WHEN** the backend's service is stopped
- **THEN** its process and its datapath are gone when the stop returns, LAN clients and the router can still reach external networks, and all their traffic goes direct

#### Scenario: sing-box killed
- **WHEN** sing-box is killed
- **THEN** within 5 seconds its TUN, its tables and its routing rules are gone, and once procd has started it again the router holds one sing-box's routing rules, not two

#### Scenario: A backend that ends again and again
- **WHEN** the backend runs and the instance procd holds for it is inspected
- **THEN** procd starts it again 5 seconds after each end, without a limit

### Requirement: Register a health check
Each backend SHALL register a check with the health check. While the backend is the proxy's and starts at boot, the check passes only when it is running and its datapath is in place: honk's programs attached to every bound interface that currently exists, the WAN among them; sing-box's TUN, up, and its table. Otherwise the check passes.

#### Scenario: Proxy not running
- **WHEN** the health check runs while the backend runs without a part of its datapath, and again once the backend is stopped
- **THEN** the backend's check fails both times

#### Scenario: Programs missing from the WAN
- **WHEN** honk runs and one of its programs is detached from pppoe-wan
- **THEN** the honk check fails

#### Scenario: A backend that is not the proxy's
- **WHEN** the backend that is not selected is enabled at boot too, and refuses to start
- **THEN** its check passes

## ADDED Requirements

### Requirement: A start that needs nothing from the internet
The backend SHALL start, and hold its datapath, whether or not the lists its rules name can be fetched, as at a boot before the WAN is up. A rule whose list has not arrived SHALL match nothing, and the list SHALL be fetched in the background, a failed fetch tried again within a minute.

#### Scenario: A list that cannot be fetched
- **WHEN** the model's rules name a list by its code and nothing answers where the list is fetched from, and the backend is started
- **THEN** it holds its datapath, and traffic to a proxied target leaves through the proxy node

### Requirement: A reload hands over what changed
A reload of the backend's service SHALL render the model and make the running backend take its configuration only when that differs from the one it runs. A backend that ended, and is to be started again, SHALL start with that configuration. A configuration the backend's check refuses SHALL leave the backend running as it is. A stopped backend SHALL stay stopped.

#### Scenario: A reload without a change
- **WHEN** the running backend's service is reloaded and nothing has changed
- **THEN** the same process runs on, and nothing of its datapath is made anew

#### Scenario: A configuration the backend refuses
- **WHEN** the backend's configuration becomes one its check refuses, and its service is reloaded
- **THEN** the reload fails, the same process runs on, and traffic to a proxied target still leaves through the proxy node

#### Scenario: A reload between two runs of the backend
- **WHEN** the backend is killed, and its service is reloaded with a changed model before the backend has been started again
- **THEN** the backend starts with the configuration of the changed model

### Requirement: Multipath TCP clients do not wait for sing-box
sing-box's datapath SHALL take a connection that a client of the LAN side opens with Multipath TCP as plain TCP, from its first packet on.

#### Scenario: A Multipath TCP connection to a proxied target
- **WHEN** a LAN client that asks for Multipath TCP connects to a target that the rules classify as proxied
- **THEN** the connection is made within 2 seconds, before the client would try without Multipath TCP, and the target sees the proxy node's egress address
