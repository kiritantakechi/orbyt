# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: The firmware's model
The firmware SHALL have a model of its own outside `/etc/orbyt-proxy`, which the engine SHALL take while that directory has no file of a model, and never merge with one. The image SHALL have no file in `/etc/orbyt-proxy`, so that an upgrade leaves the router's model as it was, whatever its files are called.

#### Scenario: A router without a model
- **WHEN** `/etc/orbyt-proxy` has no file of a model, as in the image, and the engine renders
- **THEN** the backend's configuration is the one of the firmware's model, which dials no node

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

### Requirement: Nodes that cannot be behind another left out
A node that the selected backend cannot dial behind every node that may be before it SHALL be left out of the group with that way, and SHALL NOT be dialed from the router in its place. The engine SHALL name it at every rendering, with its way and the reason, as it names a node that the backend cannot dial at all.

#### Scenario: A node that goes behind no other
- **WHEN** a group with a way takes nodes whose protocol, transport or settings honk dials from the router alone, and nodes over QUIC whose way has a node without UDP
- **THEN** honk's configuration has none of them behind that group, the engine names each with its way and the reason, and sing-box's has them all
