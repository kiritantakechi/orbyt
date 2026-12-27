# Proposal

## Why

The maintainer asked on 2026-12-26 for chained proxies in `orbyt-proxy`, for configuration files that depend less on each other, and for the engine to be as general as it can be, its code reading as if written in one go.

- **The model has no chain.** A node with an address worth having, a residential one say, is often slow or unreachable from the mainland, while a provider's nodes nearby are fast and reach it well. Both backends dial one node through another, each by means of its own; the model names neither.
- **The model's files lean on each other.** They are merged table by table: a group belongs to one file as a whole, a value missing from the file that names the table is an error there, and an error found after the merge names no file. So the secrets and the rules can live apart, but a group's nodes and its policy cannot.
- **An upgrade can break the model.** The image has its template in `/etc/orbyt-proxy`, beside the files that a push installs. The first upgrade of a router whose model has files of other names puts the template back beside them: two files then set each value, the engine refuses the model, and the backend goes on with what it last rendered.
- **The backends disagree on what a node is.** honk ignores an entry whose node another has, and the engine knew only of links that differ in their names alone. With chains that would cost the proxy: honk refuses its whole configuration for a chain that ends in an entry it ignored.

## What Changes

- **A group may be dialed through another**: `via` in `[[group]]`, the word that a DNS server and the geodata have for it already. Each node of the group, a subscription's or an own one, is dialed through the node that the other group chooses, which may be behind a third group in turn.
- **One plan for both backends**: which nodes there are, by which way each is dialed, what every group chooses among and what is left out, with the names and the reasons, is worked out once; a backend says how it takes a link, whether it dials it behind others, and which nodes are one to it.
- **What honk cannot chain is left out, named**, and never dialed from the router in its place.
- **Files merge value by value**: any key in any file, a named entry's keys from several; the whole is checked once it is merged, and an error names the entry it is about, or the file and the line of one without a name.
- **The firmware's model has a directory of its own**, `/usr/share/orbyt-proxy`, which the engine takes while `/etc/orbyt-proxy` holds none. It is four files, one for each concern, and the private repository starts with them.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/proxy-engine`: nodes dialed through a group, and what a backend cannot chain; an entry of the model in several files; the firmware's model.

## Impact

- `crates/orbyt-proxy`: the model's loading and checks, the new plan, both renderers. No new dependency.
- `feed/utils/orbyt-daemons`: the model's place in the image; a release up.
- `scripts/config-init.sh`: a new private repository has `proxy/nodes.toml.enc`, `groups.toml.enc`, `route.toml.enc` and `dns.toml.enc`. `config-push` takes any names, as before.
- Tests: a second socks5 exit in the sandbox, which takes connections from the first alone; the engine's suites against each backend.
- Documents: `docs/ops.md`, `docs/patches.md`.
- A model that the engine takes today renders as before, so an existing private repository needs no change. A router of a development build keeps the template it has in `/etc/orbyt-proxy` until the next push replaces the directory.
