# network/proxy-engine Specification

## Purpose

Describe the proxy once, in a model that names nothing of a backend's, and turn it into the backend's configuration: the engine fetches the subscriptions itself, keeps each one's last good copy, selects every group's nodes, leaves out and names the nodes the backend cannot dial, and writes the configuration only once the backend's own check passes it.

## Requirements

### Requirement: One model for the proxy
The proxy SHALL be described by one model that names nothing of a backend's, the TOML files of `/etc/orbyt-proxy`. Any file MAY set any key: they SHALL be merged in name order, tables key by key, named entries by their names. A value that two files set, one that none sets and the model needs, a key it does not know, the firmware's settings among them, and a value that a backend would refuse SHALL be refused, naming the file, the key or the entry. A model that passes SHALL start either backend.

#### Scenario: A model in two files
- **WHEN** the rules are in one file of the model and the node and the API's token in another
- **THEN** the engine renders the same configuration as from one file that holds both, and refuses a third file that sets a value again, naming it

#### Scenario: An entry in two files
- **WHEN** a group's nodes are in one file of the model and the way they are dialed in another that names the group, and then a file names a subscription and none gives its URL
- **THEN** the engine renders the same configuration as from one file that holds the whole group, and refuses the subscription, naming it and the key

#### Scenario: A key the model does not know
- **WHEN** a model that sets honk's `lan_interface` is rendered
- **THEN** the engine refuses it, naming the file and the key, and the backend's configuration is unchanged

#### Scenario: A value that one backend refuses
- **WHEN** a model has a prefix length with a leading zero, an expression that only one regular expression engine reads, or a group that names a member twice
- **THEN** the engine refuses the model, naming the key and the value, whichever backend is selected

#### Scenario: A model at the edges of what it may say
- **WHEN** the model has its nodes tested every hour, a DNS server given by its name and asked directly, and a group that tests nodes, takes none and falls back to direct, and the backend starts with it
- **THEN** the backend holds its datapath, proxied traffic goes through the proxy node, and what the rules send to that group goes direct

### Requirement: The firmware's model
The firmware SHALL have a model of its own outside `/etc/orbyt-proxy`, which the engine SHALL take while that directory has no file of a model, and never merge with one. The image SHALL have no file in `/etc/orbyt-proxy`, so that an upgrade leaves the router's model as it was, whatever its files are called.

#### Scenario: A router without a model
- **WHEN** `/etc/orbyt-proxy` has no file of a model, as in the image, and the engine renders
- **THEN** the backend's configuration is the one of the firmware's model, which dials no node

### Requirement: Subscriptions fetched direct
The engine SHALL fetch each subscription itself, an `https` URL's server checked against the system's CA bundle, from sockets that carry the router's bypass mark, resolving its host at the model's bootstrap resolver, else the WAN's: a fetch SHALL go direct whatever the rules say of its address, and SHALL NOT need a backend running. A subscription SHALL list share links, one per line, base64-encoded or not.

#### Scenario: A subscription at a proxied address
- **WHEN** the rules send a subscription's address through the proxy, and the engine updates
- **THEN** the subscription is fetched from the router's WAN address, and its node is in the backend's configuration and carries the proxied traffic

### Requirement: Subscriptions fetched when due
cron SHALL run the engine's update every hour. An update SHALL fetch a subscription only once its interval, a day unless the model sets one, has passed since its last good fetch, render the backend's configuration from the copies it holds, and have the backend's service reload it, whether or not the rendering changed.

#### Scenario: An update within the interval
- **WHEN** the engine updates twice within a subscription's interval
- **THEN** it fetched the subscription once, and root's crontab runs the update every hour

#### Scenario: An update after a reload that did not come
- **WHEN** the backend's configuration was rendered anew and the running backend was not told, and the engine updates
- **THEN** the backend runs with the new configuration

### Requirement: A fetch ends within a minute
A fetch SHALL end within a minute, its lookup and its redirects included, however slowly its server or its resolver answers, and SHALL take every answer that comes in that time. A resolver's answer too long for UDP SHALL be asked for over TCP, and a host's addresses of both families SHALL be tried in turn.

#### Scenario: An answer that takes its time
- **WHEN** a resolver answers the first sending of a query only after the second, or a wait for an answer is interrupted
- **THEN** the answer is taken

#### Scenario: A server that never ends its answer
- **WHEN** a server goes on sending a little at a time
- **THEN** the fetch fails once its time is up

#### Scenario: A redirect that names a page of its own
- **WHEN** a server redirects to a location that is a path with an address in its query, or a query alone
- **THEN** the fetch goes on at the same server, at that path, or at the same path with that query

### Requirement: A failed fetch keeps the last good copy
The engine SHALL keep each subscription's last good list of links on the router, root's alone, written only when the links change. A fetch that fails, whose answer ends early or that lists no share link SHALL keep that copy, say so naming the subscription, and exit nonzero, and the copy's nodes SHALL stay in the backend's configuration. The copy of a subscription the model no longer names SHALL go at the next fetch.

#### Scenario: A subscription gone
- **WHEN** a subscription the engine has fetched answers with HTTP status 404, and the engine fetches every subscription again
- **THEN** the fetch exits nonzero, naming the status and the copy that stays, the copy is root's alone, the next update renders the configuration as before, and the proxied traffic still goes through the subscription's node

#### Scenario: An answer that is no list
- **WHEN** a provider answers with a sentence and the address of a web page
- **THEN** the answer lists no share link

#### Scenario: An answer that ends early
- **WHEN** a connection ends before the answer is whole, by its length, its chunks or the end of its TLS session
- **THEN** the fetch fails

### Requirement: Groups select their nodes by name
The engine SHALL select each group's nodes itself: a filter takes the nodes of the sources it names, own nodes or subscriptions, all unless it names some, whose name matches its regular expression and not its exclusion. Nodes SHALL come own first, then each subscription's in the model's order, a link given twice once, named by their links, a taken name getting a number. Every backend SHALL get the same members in the same order. A group left with none SHALL stand for its fallback.

#### Scenario: A group of one region's nodes
- **WHEN** a group's filter takes two subscriptions' nodes whose names match a region's and excludes the expired ones, and another group's filters take an own node by its name and a subscription's nodes by a name of any case
- **THEN** the first group's members are the region's nodes that have not expired, and the second's the own node, then the subscription's

#### Scenario: A group left with no node
- **WHEN** a group takes the nodes of a name that no node has, beside a group of every node
- **THEN** either backend gets the group without a node, with its fallback in their place

### Requirement: Nodes dialed through a group
A group MAY name another as the way to its nodes, a subscription's or own ones: the backend SHALL dial each through the node which that group chooses, so that a target sees the group's node, and that node the one before it. The group's members SHALL keep ways of their own. A group on the way MAY have a way itself. A model whose groups reach themselves, by their members, fallbacks or ways, whose chains have more than four nodes or whose groups nest more than eight deep SHALL be refused.

#### Scenario: A node behind another
- **WHEN** the rules send a target to a group whose node takes connections from another node alone, and the group's way is a group of that other node
- **THEN** the target sees the address of the group's node

#### Scenario: Every node of a list on the way
- **WHEN** a group has every node of the links that the engine's tests render, and its way is a group of one node
- **THEN** the backend's own check passes the configuration

#### Scenario: A node in groups of different ways
- **WHEN** two groups take a node by one way and a third by another
- **THEN** the backend has the node once for each way, named for it, beside the one that the router dials, and each group chooses the one of its own way

#### Scenario: A chain that no backend follows
- **WHEN** a group's way leads back to it, or leads through more nodes or groups than either backend follows
- **THEN** the engine refuses the model, naming the group or the groups of the cycle

### Requirement: Nodes the backend cannot dial left out, named
A node whose link the selected backend cannot dial, by its scheme, its transport or what the backend would refuse its whole configuration for, SHALL be left out of the backend's configuration, and the engine SHALL name it in the log at every rendering, with the reason, so that one node never costs the others. A link that spells a value otherwise than the backend does SHALL be dialed, and nodes that the backend cannot tell apart SHALL be one.

#### Scenario: A subscription with a node the backend does not dial
- **WHEN** a subscription lists a node of a scheme the backend does not dial beside one that it dials
- **THEN** the update names the node it leaves out, the backend's configuration lacks it, and dials the other node alone

#### Scenario: Each part of a link
- **WHEN** links whose parts the backends read, spell otherwise, lack or would refuse are rendered for each backend
- **THEN** each node is dialed, or left out with the reason that is the part's

#### Scenario: Every node of a list at once
- **WHEN** a model has a node for each of those links that a backend dials, and the engine renders it for that backend
- **THEN** the backend's own check passes the configuration

#### Scenario: A server under two names
- **WHEN** a subscription's note on the traffic left copies the link of a node that follows it
- **THEN** honk's configuration has the server once, by the node's name, in every group that takes either

### Requirement: Nodes that cannot be behind another left out
A node that the selected backend cannot dial behind every node that may be before it SHALL be left out of the group with that way, and SHALL NOT be dialed from the router in its place. The engine SHALL name it at every rendering, with its way and the reason, as it names a node that the backend cannot dial at all.

#### Scenario: A node that goes behind no other
- **WHEN** a group with a way takes nodes whose protocol, transport or settings honk dials from the router alone, and nodes over QUIC whose way has a node without UDP
- **THEN** honk's configuration has none of them behind that group, the engine names each with its way and the reason, and sing-box's has them all

### Requirement: The backend's configuration rendered from the model
The selected backend's configuration SHALL be rendered from the model and the subscriptions' copies, and written only once the backend's own check, as its service would run it, passes it; an unchanged rendering SHALL NOT be written. The backend's start and reload SHALL render first. A model that does not render SHALL leave the last configuration that did, which the backend then runs, and be logged with the engine's reason.

#### Scenario: A model that does not render
- **WHEN** the model routes to a group it does not declare, and the backend restarts
- **THEN** the backend runs the last configuration that rendered, the engine's reason is logged, and the proxied traffic still goes through the proxy

### Requirement: One backend at a time
One backend, sing-box or honk, SHALL run the proxy at a time: the router's selection, sing-box unless changed, names it, and only it MAY start. A backend not selected SHALL refuse to start, logging why. A switch SHALL render the model for the new backend first, and change nothing when that fails; otherwise it SHALL select the new backend, stop and disable the other, and leave the new one enabled if either was and running if either ran, whatever an earlier switch left undone.

#### Scenario: Switch the backend
- **WHEN** the proxy runs and the engine switches it to the other backend, and later back
- **THEN** the selection names the other backend, the one that ran is stopped, disabled and its datapath gone, the other is enabled and holds the proxy's traffic, which goes through the node, the backend not selected refuses to start, logging why, and the switch back restores the first

#### Scenario: Switch to a backend the model does not render for
- **WHEN** the model routes to a group it does not declare and the engine switches to the other backend
- **THEN** the switch exits nonzero with the engine's reason, the selection is unchanged, the running backend's process runs on, and the other stays disabled

#### Scenario: A proxy that is not both on and enabled
- **WHEN** the proxy runs without starting at boot, or starts at boot and was stopped, or an earlier switch left both backends enabled, and the engine switches
- **THEN** the other backend is stopped and disabled, and the new one is started only if the proxy ran and enabled only if it was

#### Scenario: Switch to the selected backend
- **WHEN** the selected backend runs, the other starts at boot, as a switch cut short leaves it, and the engine switches to the selected one
- **THEN** the other no longer starts at boot, and the selected one's process runs on, enabled

### Requirement: The proxy in the web interface
The proxy SHALL have one page in the web interface, whichever backend runs it. It SHALL show the selected backend, each backend's service, the model's subscriptions with their nodes and last fetch, the nodes each backend leaves out and where the API and its web UI listen, nothing secret among them, and the last messages of the engine and, apart, of the backend. There an administrator SHALL start, stop and restart the proxy, set its start at boot, fetch every subscription and switch the backend.

#### Scenario: The proxy's state
- **WHEN** the proxy runs with a subscription fetched and the API on, and its page is read
- **THEN** it shows the selected backend running, enabled and holding the proxy's traffic, the other installed and off, the subscription's nodes and when it was fetched, the node neither backend dials as left out by each, and the API's address, allowed host and web UI path, without the subscription's address, a share link or the API's token

#### Scenario: Update from the page
- **WHEN** a subscription was fetched within its interval and the page's update runs
- **THEN** the subscription is fetched again, the proxied traffic goes through the subscription's node, and the engine's lines are among the page's recent messages, whatever the backend has logged since, whose own lines are apart

#### Scenario: Switch from the page
- **WHEN** the page switches the proxy to a backend the firmware lacks, then to the other backend, and the engine switches it back
- **THEN** the first is refused and changes nothing, the second selects the other backend, which the page shows enabled and holding the proxy's traffic while the first is disabled, the proxied traffic goes through the node, and the switch back restores the first

#### Scenario: The proxy's service from the page
- **WHEN** the page restarts the proxy, stops it, starts it, and turns its start at boot off and on
- **THEN** a new process of the backend takes over at the restart, the stop leaves no process and no datapath, which the page shows, the start brings the proxy back holding its traffic, and the backend's start at boot follows the switch

### Requirement: One run of the engine at a time
The engine's runs that fetch or switch SHALL run one at a time, each waiting for the one before, and the backend's service SHALL start and reload whatever the engine does meanwhile. While one runs, or the backend's service starts, stops or restarts, the proxy's page SHALL show the proxy busy and refuse to start, stop, restart, update or switch it, saying why; its start at boot SHALL stay open.

#### Scenario: An operation while another runs
- **WHEN** an update of the engine waits for the lock another run holds, and the page is asked to start, stop, restart, update and switch
- **THEN** the page shows the proxy busy and refuses each, and once the lock is let go the waiting update runs and the page is no longer busy

#### Scenario: A reload while an update runs
- **WHEN** the model has changed, and the backend's service reloads while an update has the backend check the new configuration
- **THEN** both end, the backend runs with the new configuration, which is all they leave in its place, and the proxied traffic goes through the proxy node
