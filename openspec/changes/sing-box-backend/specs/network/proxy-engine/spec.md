# Spec Delta

## MODIFIED Requirements

### Requirement: One model for the proxy
The proxy SHALL be described by one model, the TOML files of `/etc/orbyt-proxy` merged in name order, that names nothing of a backend's: general settings, subscriptions, own nodes, groups, route rules, DNS, the API and geodata. A value that two files set, and a key the model does not know, the firmware's settings among them, SHALL be refused, naming the file.

#### Scenario: A model in two files
- **WHEN** the rules are in one file of the model and the node and the API's token in another
- **THEN** the engine renders the same configuration as from one file that holds both, and refuses a third file that sets a value again, naming it

#### Scenario: A key the model does not know
- **WHEN** a model that sets honk's `lan_interface` is rendered
- **THEN** the engine refuses it, naming the file and the key, and the backend's configuration is unchanged

### Requirement: Subscriptions fetched direct
The engine SHALL fetch each subscription itself, an `https` URL's server checked against the system's CA bundle, from sockets that carry the router's bypass mark, resolving its host at the model's bootstrap resolver, else the WAN's: a fetch SHALL go direct whatever the rules say of its address, and SHALL NOT need a backend running. A subscription SHALL list share links, one per line, base64-encoded or not.

#### Scenario: A subscription at a proxied address
- **WHEN** the rules send a subscription's address through the proxy, and the engine updates
- **THEN** the subscription is fetched from the router's WAN address, and its node is in the backend's configuration and carries the proxied traffic

### Requirement: The backend's configuration rendered from the model
The selected backend's configuration SHALL be rendered from the model and the subscriptions' copies, and written only once the backend's own check, as its service would run it, passes it; an unchanged rendering SHALL NOT be written. The backend's start and reload SHALL render first. A model that does not render SHALL leave the last configuration that did, which the backend then runs, and be logged with the engine's reason.

#### Scenario: A model that does not render
- **WHEN** the model routes to a group it does not declare, and the backend restarts
- **THEN** the backend runs the last configuration that rendered, the engine's reason is logged, and the proxied traffic still goes through the proxy

## REMOVED Requirements

### Requirement: Nodes a backend cannot dial left out, named
**Reason**: its scenario named honk; with two backends, the requirement holds for whichever is selected.
**Migration**: "Nodes the backend cannot dial left out, named", below, with the same behavior for either backend.

## ADDED Requirements

### Requirement: Nodes the backend cannot dial left out, named
A node whose link the selected backend cannot dial, by its scheme, its transport or what the backend would refuse its whole configuration for, SHALL be left out of the backend's configuration, and the engine SHALL name it in the log at every rendering, with the reason, so that one node never costs the others.

#### Scenario: A subscription with a node the backend does not dial
- **WHEN** a subscription lists a node of a scheme the backend does not dial beside one that it dials
- **THEN** the update names the node it leaves out, the backend's configuration lacks it, and dials the other node alone

### Requirement: One backend at a time
One backend, honk or sing-box, SHALL run the proxy at a time: the router's selection, honk unless changed, names it, and only it MAY start. A backend not selected SHALL refuse to start, logging why. A switch SHALL render the model for the new backend first, and change nothing when that fails; otherwise it SHALL select the new backend, and, if the proxy was on, stop and disable the old one before it enables and starts the new.

#### Scenario: Switch the backend
- **WHEN** the proxy runs and the engine switches it to the other backend, and later back
- **THEN** the selection names the other backend, the one that ran is stopped, disabled and its datapath gone, the other is enabled and holds the proxy's traffic, which goes through the node, the backend not selected refuses to start, logging why, and the switch back restores the first

#### Scenario: Switch to a backend the model does not render for
- **WHEN** the model routes to a group it does not declare and the engine switches to the other backend
- **THEN** the switch exits nonzero with the engine's reason, the selection is unchanged, the running backend's process runs on, and the other stays disabled
