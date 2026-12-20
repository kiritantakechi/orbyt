# network/proxy-engine Specification

## Purpose

Describe the proxy once, in a model that names nothing of a backend's, and turn it into the backend's configuration: the engine fetches the subscriptions itself, keeps each one's last good copy, selects every group's nodes, leaves out and names the nodes the backend cannot dial, and writes the configuration only once the backend's own check passes it.

## Requirements

### Requirement: One model for the proxy
The proxy SHALL be described by one model, the TOML files of `/etc/orbyt-proxy` merged in name order, that names nothing of a backend's: general settings, subscriptions, own nodes, groups, route rules, DNS, the API and geodata. A value that two files set, and a key the model does not know, the firmware's settings among them, SHALL be refused, naming the file.

#### Scenario: A model in two files
- **WHEN** the rules are in one file of the model and the node and the API's token in another
- **THEN** the engine renders the same configuration as from one file that holds both, and refuses a third file that sets a value again, naming it

#### Scenario: A key the model does not know
- **WHEN** a model that sets honk's `lan_interface` is rendered
- **THEN** the engine refuses it, naming the file and the key, and honk's configuration is unchanged

### Requirement: Subscriptions fetched direct
The engine SHALL fetch each subscription itself, an `https` URL's server checked against the system's CA bundle, from sockets that carry the router's bypass mark, resolving its host at the model's bootstrap resolver, else the WAN's: a fetch SHALL go direct whatever the rules say of its address, and SHALL NOT need a backend running. A subscription SHALL list share links, one per line, base64-encoded or not.

#### Scenario: A subscription at a proxied address
- **WHEN** the rules send a subscription's address through the proxy, and the engine updates
- **THEN** the subscription is fetched from the router's WAN address, and its node is in honk's configuration and carries the proxied traffic

### Requirement: Subscriptions fetched when due
cron SHALL run the engine's update every hour. An update SHALL fetch a subscription only once its interval, a day unless the model sets one, has passed since its last good fetch, and render the backend's configuration from the copies it holds.

#### Scenario: An update within the interval
- **WHEN** the engine updates twice within a subscription's interval
- **THEN** it fetched the subscription once, and root's crontab runs the update every hour

### Requirement: A failed fetch keeps the last good copy
The engine SHALL keep each subscription's last good list of links on the router, root's alone, written only when the links change. A fetch that fails, or that lists no link, SHALL keep that copy, say so naming the subscription, and exit nonzero, and the copy's nodes SHALL stay in the backend's configuration. The copy of a subscription the model no longer names SHALL go at the next fetch.

#### Scenario: A subscription gone
- **WHEN** a subscription the engine has fetched answers with HTTP status 404, and the engine fetches every subscription again
- **THEN** the fetch exits nonzero, naming the status and the copy that stays, the copy is root's alone, the next update renders the configuration as before, and the proxied traffic still goes through the subscription's node

### Requirement: Groups select their nodes by name
The engine SHALL select each group's nodes itself: a filter takes the nodes of the sources it names, own nodes or subscriptions, all unless it names some, whose name matches its regular expression and not its exclusion. Nodes SHALL come own first, then each subscription's in the model's order, a link given twice once, named as their links name them, a name already taken getting a number. Every backend SHALL get the same members in the same order.

#### Scenario: A group of one region's nodes
- **WHEN** a group's filter takes two subscriptions' nodes whose names match a region's and excludes the expired ones, and another group's filters take an own node by its name and a subscription's nodes by a name of any case
- **THEN** the first group's members are the region's nodes that have not expired, and the second's the own node, then the subscription's

### Requirement: Nodes a backend cannot dial left out, named
A node whose link a backend cannot dial, by its scheme or by what the backend would refuse its whole configuration for, SHALL be left out of that backend's configuration, and the engine SHALL name it in the log at every rendering, so that one node never costs the others.

#### Scenario: A subscription with a node honk does not dial
- **WHEN** a subscription lists a node of a scheme honk does not dial beside one that it dials
- **THEN** the update names the node it leaves out, honk's configuration lacks it, and the other node is in it

### Requirement: The backend's configuration rendered from the model
The backend's configuration SHALL be rendered from the model and the subscriptions' copies, and written only once the backend's own check, as its service would run it, passes it; an unchanged rendering SHALL NOT be written. The backend's start and reload SHALL render first. A model that does not render SHALL leave the last configuration that did, which the backend then runs, and be logged with the engine's reason.

#### Scenario: A model that does not render
- **WHEN** the model routes to a group it does not declare, and honk restarts
- **THEN** honk runs the last configuration that rendered, the engine's reason is logged, and the proxied traffic still goes through the proxy
