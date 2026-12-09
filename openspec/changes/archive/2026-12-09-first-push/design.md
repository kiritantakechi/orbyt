# Design

## Context

- config-push applies each changed service in turn, each a run of `device.uc apply <service>` over SSH: it saves the service's files, writes the new ones, reloads it, and waits until it is back and every daemon that ran before has run on unrestarted for as long as procd may take to act on the change (device-integrity D8); otherwise it puts the service back and fails.
- The services come in name order. The network's carries the PPPoE account, which a new router has not got before its first push; honk's is the router's DNS (dnsmasq asks it first, and falls back to the line's resolvers while it does not answer, until the `dhcp` template turns the fallback off) and the route of the router's own traffic (honk-router-traffic).
- The certificate is issued on its configuration's change, in the background, and once a day after; the dynamic DNS services and the tunnel retry on their own. cloudflared exits when it finds no edge, and procd starts it again after 5 s, without limit (packages 0027).

## Goals / Non-Goals

**Goals:**
- One push sets a new router up: every service that reaches the internet starts with the WAN up and honk running.
- A push fails only for what it changed.

**Non-Goals:**
- An order for every service: beyond the network and honk, none needs another's push first.
- Waiting for honk's nodes: honk's own check says when it runs; a subscription is fetched direct as it starts.

## Decisions

### D1. The network first, honk next

The host script applies the network's configuration first, honk's second, then the others in name order, as before. The network brings the WAN; honk then carries the router's DNS and its traffic, as it will after the push, so a service pushed after it never reaches the internet past it. Alternatives considered: an order in each service's files (one rule for two services); pushing everything twice (the guide's workaround).

### D2. The WAN waited for, never required

After the network's push came back, `apply network` waits up to 60 s for `network.interface.wan` to be up, when it starts on its own. A WAN that stays down is reported, and fails nothing: the LAN is back, which is what the network's push is judged by, and a wrong account or a line that is down is the owner's to see, not a reason to put the network back.

### D3. Daemons restarting by themselves are watched for first

Before the first service is pushed, `device.uc unsteady` samples procd's daemons every 2 s for 15 s, three times procd's default respawn delay, and keeps in `/tmp/orbyt-push/unsteady` those that stopped, started or changed incarnation meanwhile, naming them on standard error. `apply` leaves them out of the daemons a service is held to. A daemon that a service's push sets restarting still fails that push: it ran steadily before. Alternatives considered: holding a service only to the daemons its configuration concerns (procd's triggers do not say which); watching before every service (15 s each).

## Risks / Trade-offs

- [A daemon that restarts by itself fails no push for the rest of it] → it is named; one that a push breaks outright still fails its service, having run steadily before.
- [A push that changes anything takes 15 s more] → a push is rare and the owner's own.
