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
- **THEN** the engine refuses it, naming the file and the key, and the backend's configuration is unchanged

### Requirement: Subscriptions fetched direct
The engine SHALL fetch each subscription itself, an `https` URL's server checked against the system's CA bundle, from sockets that carry the router's bypass mark, resolving its host at the model's bootstrap resolver, else the WAN's: a fetch SHALL go direct whatever the rules say of its address, and SHALL NOT need a backend running. A subscription SHALL list share links, one per line, base64-encoded or not.

#### Scenario: A subscription at a proxied address
- **WHEN** the rules send a subscription's address through the proxy, and the engine updates
- **THEN** the subscription is fetched from the router's WAN address, and its node is in the backend's configuration and carries the proxied traffic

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

### Requirement: Nodes the backend cannot dial left out, named
A node whose link the selected backend cannot dial, by its scheme, its transport or what the backend would refuse its whole configuration for, SHALL be left out of the backend's configuration, and the engine SHALL name it in the log at every rendering, with the reason, so that one node never costs the others.

#### Scenario: A subscription with a node the backend does not dial
- **WHEN** a subscription lists a node of a scheme the backend does not dial beside one that it dials
- **THEN** the update names the node it leaves out, the backend's configuration lacks it, and dials the other node alone

### Requirement: The backend's configuration rendered from the model
The selected backend's configuration SHALL be rendered from the model and the subscriptions' copies, and written only once the backend's own check, as its service would run it, passes it; an unchanged rendering SHALL NOT be written. The backend's start and reload SHALL render first. A model that does not render SHALL leave the last configuration that did, which the backend then runs, and be logged with the engine's reason.

#### Scenario: A model that does not render
- **WHEN** the model routes to a group it does not declare, and the backend restarts
- **THEN** the backend runs the last configuration that rendered, the engine's reason is logged, and the proxied traffic still goes through the proxy

### Requirement: One backend at a time
One backend, honk or sing-box, SHALL run the proxy at a time: the router's selection, honk unless changed, names it, and only it MAY start. A backend not selected SHALL refuse to start, logging why. A switch SHALL render the model for the new backend first, and change nothing when that fails; otherwise it SHALL select the new backend, and, if the proxy was on, stop and disable the old one before it enables and starts the new.

#### Scenario: Switch the backend
- **WHEN** the proxy runs and the engine switches it to the other backend, and later back
- **THEN** the selection names the other backend, the one that ran is stopped, disabled and its datapath gone, the other is enabled and holds the proxy's traffic, which goes through the node, the backend not selected refuses to start, logging why, and the switch back restores the first

#### Scenario: Switch to a backend the model does not render for
- **WHEN** the model routes to a group it does not declare and the engine switches to the other backend
- **THEN** the switch exits nonzero with the engine's reason, the selection is unchanged, the running backend's process runs on, and the other stays disabled

### Requirement: The proxy in the web interface
The proxy SHALL have one page in the web interface, whichever backend runs it. It SHALL show the selected backend and each backend's service, honk marked experimental, the model's subscriptions with their nodes and last fetch, the nodes each backend leaves out and where the API and its web UI listen, nothing secret among them. From it an administrator SHALL start, stop and restart the proxy, turn its start at boot on and off, fetch every subscription now, and switch the backend.

#### Scenario: The proxy's state
- **WHEN** the proxy runs with a subscription fetched and the API on, and its page is read
- **THEN** it shows the selected backend running, enabled and holding the proxy's traffic, the other installed and off, honk marked experimental, the subscription's nodes and when it was fetched, the node neither backend dials as left out by each, and the API's address, allowed host and web UI path, without the subscription's address, a share link or the API's token

#### Scenario: Update from the page
- **WHEN** a subscription was fetched within its interval and the page's update runs
- **THEN** the subscription is fetched again, the engine's lines are among the page's recent messages, and the proxied traffic goes through the subscription's node

#### Scenario: Switch from the page
- **WHEN** the page switches the proxy to a backend the firmware lacks, then to the other backend, and the engine switches it back
- **THEN** the first is refused and changes nothing, the second selects the other backend, which the page shows enabled and holding the proxy's traffic while the first is disabled, the proxied traffic goes through the node, and the switch back restores the first

#### Scenario: The proxy's service from the page
- **WHEN** the page restarts the proxy, stops it, starts it, and turns its start at boot off and on
- **THEN** a new process of the backend takes over at the restart, the stop leaves no process and no datapath, which the page shows, the start brings the proxy back holding its traffic, and the backend's start at boot follows the switch

### Requirement: One run of the engine at a time
The engine's runs that fetch or switch SHALL run one at a time, each waiting for the one before. While one runs, or the backend's service starts, stops or restarts, the proxy's page SHALL show the proxy busy and refuse to start, stop, restart, update or switch it, saying why; its start at boot SHALL stay open.

#### Scenario: An operation while another runs
- **WHEN** an update of the engine waits for the lock another run holds, and the page is asked to start, stop, restart, update and switch
- **THEN** the page shows the proxy busy and refuses each, and once the lock is let go the waiting update runs and the page is no longer busy
