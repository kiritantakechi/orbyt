# Proposal

## Why

On 2026-12-09 the maintainer asked what was still to be polished before their router's first push ("还有可以打磨和完善的吗"), and chose to have every item done ("全部做，并进 #27"). One was config-push's:

- config-push applies the services in name order: `acme`, `cloudflared`, `ddns` and `dhcp` before `honk` and `network`. On a new router the PPPoE account arrives with the network's push, so the certificate, the dynamic DNS services and the tunnel start before the WAN is up; and before honk, the router's DNS and its route out, so they reach the internet past it, by dnsmasq's fallback to the line's resolvers, until the `dhcp` push turns that fallback off midway. The setup guide had the maintainer push, wait, push again and renew the certificate by hand.
- A push holds every service it pushes to the daemons that ran before it: one that stops or restarts meanwhile fails the service, which is put back. cloudflared ends whenever it finds no edge and procd starts it again five seconds later, for as long as the WAN is down: every service pushed after it failed on the first push, and every push fails during a WAN outage, for a restart no push made.

## What Changes

- **The network first, honk next**: config-push applies the network's configuration first and honk's second, then the others in name order.
- **The WAN waited for**: after the network's push, the router waits up to a minute for the WAN to come up. A WAN that stays down is reported and fails nothing.
- **A daemon restarting by itself holds no push**: before it pushes anything, the router watches its daemons for 15 seconds; those that stop, start or restart meanwhile are named, and no service's push is held to them.
- `docs/ops.md`: the push's steps.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ops/config-push`: the network's and honk's configuration are pushed first, the WAN is waited for; a daemon restarting by itself before the push fails no service.

## Impact

- `scripts/config-push.sh` (the order, the watch), `scripts/config-push.d/device.uc` (`unsteady`, the WAN wait).
- Tests: `tests/ops/test_config_push.py` (the first push's order; a daemon that keeps ending, beside honk's push).
- A push that changes something takes 15 seconds more.
