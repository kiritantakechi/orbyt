# Spec Delta

## MODIFIED Requirements

### Requirement: One model for the proxy
The proxy SHALL be described by one model, the TOML files of `/etc/orbyt-proxy` merged in name order, that names nothing of a backend's: general settings, subscriptions, own nodes, groups, route rules, DNS, the API and geodata. A value that two files set, a key the model does not know, the firmware's settings among them, and a value that a backend would refuse SHALL be refused, naming the file or the key. A model that passes SHALL start either backend.

#### Scenario: A model in two files
- **WHEN** the rules are in one file of the model and the node and the API's token in another
- **THEN** the engine renders the same configuration as from one file that holds both, and refuses a third file that sets a value again, naming it

#### Scenario: A key the model does not know
- **WHEN** a model that sets honk's `lan_interface` is rendered
- **THEN** the engine refuses it, naming the file and the key, and the backend's configuration is unchanged

#### Scenario: A value that one backend refuses
- **WHEN** a model has a prefix length with a leading zero, an expression that only one regular expression engine reads, or a group that names a member twice
- **THEN** the engine refuses the model, naming the key and the value, whichever backend is selected

#### Scenario: A model at the edges of what it may say
- **WHEN** the model has its nodes tested every hour, a DNS server given by its name and asked directly, and a group that tests nodes, takes none and falls back to direct, and the backend starts with it
- **THEN** the backend holds its datapath, proxied traffic goes through the proxy node, and what the rules send to that group goes direct

### Requirement: Subscriptions fetched when due
cron SHALL run the engine's update every hour. An update SHALL fetch a subscription only once its interval, a day unless the model sets one, has passed since its last good fetch, render the backend's configuration from the copies it holds, and have the backend's service reload it, whether or not the rendering changed.

#### Scenario: An update within the interval
- **WHEN** the engine updates twice within a subscription's interval
- **THEN** it fetched the subscription once, and root's crontab runs the update every hour

#### Scenario: An update after a reload that did not come
- **WHEN** the backend's configuration was rendered anew and the running backend was not told, and the engine updates
- **THEN** the backend runs with the new configuration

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

### Requirement: One run of the engine at a time
The engine's runs that fetch or switch SHALL run one at a time, each waiting for the one before, and the backend's service SHALL start and reload whatever the engine does meanwhile. While one runs, or the backend's service starts, stops or restarts, the proxy's page SHALL show the proxy busy and refuse to start, stop, restart, update or switch it, saying why; its start at boot SHALL stay open.

#### Scenario: An operation while another runs
- **WHEN** an update of the engine waits for the lock another run holds, and the page is asked to start, stop, restart, update and switch
- **THEN** the page shows the proxy busy and refuses each, and once the lock is let go the waiting update runs and the page is no longer busy

#### Scenario: A reload while an update runs
- **WHEN** the model has changed, and the backend's service reloads while an update has the backend check the new configuration
- **THEN** both end, the backend runs with the new configuration, which is all they leave in its place, and the proxied traffic goes through the proxy node

## ADDED Requirements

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
