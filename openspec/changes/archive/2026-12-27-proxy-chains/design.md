# Design

## Context

proxy-engine gave the proxy a model that names nothing of a backend's and an engine that selects each group's nodes itself; sing-box-backend a second backend, of equal standing since sing-box-default. A node is dialed from the router, one way, and a group chooses among nodes, other groups, `direct` and `block`.

The two backends chain by means of their own. sing-box's outbounds each have a `detour`: the outbound, a group among them, through which this one makes its connections; any protocol goes behind any other. honk's groups each have an `exit`: one node, dialed through whatever the group chooses, with rules on which protocols and settings can be one, four nodes at the most, and an admission that refuses the whole configuration when any group breaks them. Both were read in their sources (sing-box 1.14.11, honk 0.1.0-beta.8) and tried with the programs themselves.

## Decisions

### D1. `via`, on a group

A `[[group]]` may name another in `via`: its `nodes` are dialed through the node that the other chooses. The model has the word for this already, for a DNS server and for the geodata.

It is on the group, not on the node, since a subscription's nodes have no entry in the model to put it on, and a group already says which nodes it means. One node on the way is a group of that node. The group on the way may have a `via` itself, which makes a chain of three nodes or four.

`via` is about the group's own nodes. Its members are groups with ways of their own, or `direct` and `block`, so a group can choose between a chain and what is dialed from the router. The same node may be in groups with and without `via`: it is dialed one way in each.

Not taken: a chain as a node of its own, listing its hops, as honk's `via: a -> b` has it. It fixes every hop, so a provider's change of names breaks it, and no hop can be chosen by its latency.

### D2. One plan for both backends

`plan.rs` works out what a rendering has: the nodes dialed from the router, those dialed through a group, one for each node and group on the way, the choices and the default of every group, and the nodes left out with their reasons. A renderer writes the plan down in its backend's terms and decides nothing about nodes.

A backend is a `Dialer`: what a link is in its configuration, whether it dials that behind each of the nodes that may come before, and how many such nodes it has room for. Nodes whose links are equal in its configuration are one: the last stands for them all, as a provider's notes, which copy a node's link, come before the nodes. This replaces a pass of its own in each renderer, of which only honk's knew of equal nodes.

A node behind a group is named `<node> via <group>`, a taken name getting a number as any does. That name is what the backend's web UI and the log show. In sing-box it is an outbound with a `detour`; in honk a group of the one group on the way, with the node as its `exit`, since a honk group has one exit, and ours has as many nodes as its filters take.

### D3. What honk cannot chain

honk refuses its whole configuration for an exit it cannot dial, so the engine has to know: AnyTLS, XHTTP, a VLESS flow, encryption or multiplexing, and ECH whose configuration honk looks up never go behind another node; the protocols over QUIC go only behind nodes that all carry UDP, which depends on whether the node before is the chain's first. The rules are asked of every node that the group on the way may choose, through its members and its fallback, not of the one it chooses now. A link all in base64 is not taken apart for this: it is left out.

Such a node is left out of the group with `via`, named with its way and the reason, as a node that the backend does not dial at all is. Dialing it from the router instead would show a server the wrong address, and the user nothing.

honk's admission also refuses a configuration with more than 250 groups; each node behind a group takes one. The nodes past that are left out with the count as the reason.

honk ignores an entry whose node another entry has, and then has no node by the ignored one's name: a chain that ends in it is refused with everything else. What makes two entries one node to honk is its own list: protocol, server, user, transport, certificate name, REALITY's keys, the settings of VLESS that change its connections, but not the fingerprint, whether the certificate is checked, ECH, the ports a server hops to. `honk/entry.rs` compares links by that list, so honk gets one entry for each node. honk's patch 011, which has it ignore the later entry rather than refuse both, stays as the guard for what the engine does not know.

sing-box dials any node it knows behind any other, a VLESS flow among them.

### D4. Files merged value by value

Every key of the model is optional in a file. The files are read in name order and merged into one raw model: a table key by key, the entries that have a name by that name, lists of values and the entries without a name one after the other. A value that is set already is refused, naming the key and the file. Only then is the whole checked, so what a file needs from another is no matter of the file.

An entry without a name, a node or a rule, keeps the place where its text starts, so an error found after the merge says the file and the line. One with a name is told by its name, as it may be in several files.

Order matters for rules alone, and it is the files' order then the text's. Not taken: a priority for each rule, or includes in a fixed order. Both make a file know of others.

### D5. The limits of both

A model that loads must render for either backend (failure-paths). honk follows no more than four nodes and eight groups, so the model is refused beyond that, whichever backend runs. The check walks each group's members, its fallback and its way together: a cycle through any of the three is one, and is named by its groups. In honk a node behind a group is a group too, which the depth counts.

### D6. The firmware's model apart from the administrator's

The template goes to `/usr/share/orbyt-proxy`. The engine takes the first directory that has a file of a model, `/etc/orbyt-proxy` and then that one, unless `--model` names one. They are not merged: a default that shows through where the administrator's model is silent would be a setting nobody wrote.

`/etc/orbyt-proxy` ships empty, root's alone. The overlay of a new slot starts from the image, and an upgrade adds the kept files to it: a template there comes back beside a model whose files have other names, however often a push removed it.

The template is four files: the subscriptions and nodes, the groups, the routes, DNS. `[general]`'s keys are beside what they are about, the resolver of the nodes' names with the nodes, the check's interval with the groups. config-init encrypts each for a new private repository, so that a change of the rules never touches the file with the secrets.

### D7. Tests

The sandbox gets a second socks5 exit beside the first, which takes connections from the first's address alone. A target that sees its address was therefore reached by way of both, and a backend that dialed it from the router would reach nothing. The links of the engine's own corpus are rendered behind a group and given to the backend's check on the router, as they are without one: that is where honk's rules and the engine's would differ first, after a new honk.

The upgrade drill compares the model's directory as a whole, every file of it.

## Risks / Trade-offs

- [honk's `exit` is marked experimental, and its rules may move with a release] → each rule is in one file, `honk/relay.rs`, and the corpus behind a group goes through honk's own check in CI for each honk.
- [honk measures a chain only as far as the node before] → a `urltest` group there cannot rank nodes behind one group; `docs/ops.md` says so, and has the other differences.
- [honk carries UDP behind another node only for some protocols] → the engine leaves the node in, as its TCP works; `docs/ops.md` names them.
- [More groups in honk's web UI, one for each node behind a group] → their names say what they are.
