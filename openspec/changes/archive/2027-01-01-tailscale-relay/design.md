# Design

## Context

See `proposal.md` for motivation and scope. OpenWrt's `net/tailscale` package builds `cmd/tailscaled` with the `tailscale` command in it, and no `cmd/derper`. Tailscale 1.106.5 brings the rest: `tailscaled` serves a UDP Peer Relay once `RelayServerPort` is set among its preferences, and clients accept a DERP server whose certificate they pin by its SHA-256 digest (`CertName: "sha256-raw:<hex>"`), from Tailscale's policy file and from Headscale's DERP map alike. Such a server needs neither a public name nor TCP port 80.

Four properties of these programs shape the decisions:

- `tailscale up` has no flags for Peer Relay, and `tailscale up --reset` clears it at once, before the login that follows is finished.
- `tailscaled` neither writes a file nor runs a hook when its Peer Relay starts or stops to listen, and its notifications do not say so either.
- A pinned certificate is still refused after its end, and a renewed one has another fingerprint, so every tailnet that pins it would have to be told again.
- Peers use a Peer Relay only when the tailnet's policy grants them `tailscale.com/cap/relay` on it. Without the grant, a relay that is set up and reachable stays unused, and nothing says so.

## Goals / Non-Goals

**Goals:**
- Both relays ship disabled, with no port open on WAN until one is enabled, and exactly the serving ones open afterwards, across reboots, logins, and changes by any tool.
- A DERP server that works without a domain, and with the certificate that the router already has when there is one.
- `derper` with no more rights than binding its ports takes.
- Everything that the tailnet's control server needs to know, ready to copy.

**Non-Goals:**
- `derper`'s own ACME client, which needs port 80 or 443 on WAN: `acme.sh` already obtains the router's certificates over DNS-01.
- Meshing several DERP servers in one region, which a home router has no second server for.
- Editing the tailnet's policy or DERP map: both are the control server's, where the router's node has no rights.

## Decisions

### D1. `derper` from the `tailscale` source package, the router's part in `orbyt-tailscale`

`patches/packages/0029-tailscale-package-derper-in-tailscale-derper.patch` has `net/tailscale` build `tailscale.com/cmd/derper` next to `tailscaled` and package it as `tailscale-derper`, with the `derper` user and group. One source package means one download and one version for both, which matters because `derper` verifies clients through `tailscaled`'s local API. The patch stays fit for upstream: what is Orbyt's own lies in `feed/utils/orbyt-tailscale`, among Orbyt's other packages of scripts:

- `/etc/config/derper`, the service `derper`, and `orbyt-derper-prepare`, which checks the one and readies the other;
- the service `orbyt-peer-relay` (D5);
- the ucode modules `tailscale.derp`, `tailscale.localapi`, `tailscale.ports`, and `tailscale.flag`, which the page's backend shares, so that the page and the service cannot disagree on a setting.

### D2. An ACME certificate when there is one, a pinned one for good when there is not

`derper` runs with `-certmode=manual`. Before it starts, `orbyt-derper-prepare` puts in place the certificate and key that it serves, and records what it serves in `/var/run/derper/state.json`:

1. A certificate in `/etc/ssl/acme/` that covers the hostname (its own, or a wildcard's), has not ended, and matches its key. The `acme.issue` and `acme.renew` events reload the service, so that a new certificate is served as soon as it exists.
2. Otherwise a self-signed ECDSA P-384 one, made when there is none yet, kept in `/etc/derper/`, and carried through firmware upgrades. Its end is 9999-12-31, X.509's value for "no well-defined expiration date" (RFC 5280, 4.1.2.5). Its trust comes from the fingerprint, which an end date would only turn into an outage. Certificate and key are one file, renamed into place, so that a power cut leaves both or neither; one that is there is never replaced, not even when it cannot be read, because every client would have to be told of the new one.

Without a hostname the server is called `orbyt.derp.internal`, which no DNS server knows. The name is a constant, so that renaming the router changes neither certificate nor fingerprint. The DERP map entry then carries WAN's public addresses, with `none` for a family that WAN lacks, which keeps clients from looking the name up. With a hostname the entry carries the name alone.

`state.json` is a watched file of the service: a new certificate has a new digest in it and restarts `derper`, and an unchanged one does not.

### D3. `derper` with one capability, asking the router's node whom to admit

`derper` runs in `ujail` as `derper:derper` with `CAP_NET_BIND_SERVICE` alone, for ports such as 443, and `no_new_privs`. Its node key and TLS key are `root`'s, readable for its group, so that it cannot replace them.

`verify_clients` is on by default: `derper` asks `tailscaled` over its socket whether a client is a peer. An open relay would serve anyone who scans for it, and turning the check off is said on the page. It also means that a router outside the tailnet admits nobody, which the page says as well, because `derper` runs and answers TLS all the same.

Both backends of the proxy send `derper` direct by its user or process, like `tailscaled`: its answers have to leave by the WAN that the clients reached, and a relay is worth most while a proxy node is broken.

### D4. WAN rules as `procd`'s data, as `einat` has them

`fw4` renders the firewall rules that services attach in `procd`, and `procd` tells the firewall to reload when such data changes. `derper`'s init script attaches a rule for each port that it serves to its instance, as `einat`'s does for its range. The rules come and go with the service, survive every reload, and say in the ruleset whose they are.

Two alternatives were weighed. Rules in `/etc/config/firewall` would leave ports open for services that do not run. Named sets, filled by a program of our own, would spare a reload of the firewall on a change that happens once in months, at the price of a second mechanism that has to run after every reload.

### D5. Peer Relay's port by asking `tailscaled`

Peer Relay has no service of its own to attach a rule to. `orbyt-peer-relay` asks `tailscaled` every five seconds on which port the relay listens (`debug-peer-relay-sessions` in the local API) and sets the rule as the data of its own service; `procd` compares it with what it has, so that an unchanged answer costs nothing more. The page, the `tailscale` command, the operator's push, a login, a logout, and a reboot all end in that answer, so none of them has to touch the firewall. `tailscaled`'s notifications would not spare the question, because they tell of settings and not of a relay whose port was taken at first and is free later.

`tailscaled` relays also while its node is disconnected, though no peer can then ask it to, and WAN follows what listens. A random port (`0`) stays closed on WAN: `tailscaled` does not report which one it took.

It is a ucode program beside the modules that it shares with the page, rather than another daemon in `crates/`: it listens on nothing, parses only what `tailscaled` says over a socket that is `root`'s, and has no work of its own. Stopping the service has the firewall reload once more, because `procd` drops a service's data without a word.

### D6. One way to `tailscaled`: its local API

The page's backend reads the status, the preferences, and the relay's port, and changes preferences, through the local API that the `tailscale` command itself speaks. Each answer says what is wrong in a field, not in the output of a command, and `PATCH` changes only the preferences that it names.

A login needs it most. `tailscale up` refuses to run without a flag for each setting that differs from its default, and `--reset` drops what it has no flag for. The backend does what `tailscale up` does underneath: it reads the preferences, changes the control server and the wish to run, and hands them back together with the key (`start`, then `login-interactive`). Settings are never away, whether the login succeeds, fails, or is left unfinished, and the key goes into one request on a local socket, not into a file or a command line.

Only the logout runs the command, because it can take longer than `rpcd` waits. The operator's push keeps `tailscale up --reset --force-reauth`: its settings are the ones that it states.

### D7. Ports checked against what the router really listens on

`tailscale.ports` looks a port up in `/proc/net` and names the program that holds it, and compares it with `einat`'s range, whose inbound packets never reach the router's own sockets. A list of the router's services would miss containers, whatever an operator adds, and the other relay.

`orbyt-derper-prepare` and the page's backend ask the same function, so that settings which the page takes do not fail at the next boot. Settings that it refuses are not saved. Moving a port from one relay to the other takes two steps, first the relay that gives it up: the page says which one has it.

### D8. The page: two relays side by side, and what to copy

The relays are two resources of one kind, so the page shows them as two cards of one shape: what it is, whether peers can use it, its ports and endpoints, and the DERP server's buttons. "On" means that peers can really relay. Otherwise the card says what is missing: the node's connection, a port of its own, or an address to dial. Below the cards, what the control server needs folds open like the log does, each text with a button that copies it.

One form in three tabs holds the settings of the node, Peer Relay, and the DERP server, and sends only those that changed, each to its owner. The code is split along the same subjects, in the backend (`node`, `derp`, `snippets`) and in the browser (`node`, `relays`, `settings`).

`luci-lib-page` gains `page.snippet`, which copies without HTTPS too, where browsers offer no clipboard, and otherwise leaves the text selected. The page is longer than a window, so the theme keeps the latest notification in sight below the top bar.

## Risks / Trade-offs

- [WAN's address changes while the DERP server has no hostname] → The certificate and its fingerprint stay, but the DERP map entry names the old address until it is copied again. A dynamic DNS name as the hostname avoids it, which `docs/services.md` recommends.
- [A leaked self-signed key has no end date to retire it] → Deleting its file in `/etc/derper/` and restarting the service makes a new one, and the DERP map entry has to be copied again. DERP carries WireGuard packets that stay encrypted end to end, so the key exposes no traffic.
- [Peer Relay's port opens up to five seconds after the relay listens] → Peers retry for longer than that, and nothing else waits for it.
- [`tailscaled`'s local API is not a stable interface] → `tailscale` and `tailscaled` are one version in the image, unit tests hold the requests, and the system tests log in, relay, and restart against the real program at each upgrade.
