# Design

## Context

- honk binds the interfaces named by `HONK_LAN` (`honk.sh`) as `lan_interface`, in the firmware's settings, and binds each as it appears (network/transparent-proxy, "Bind the LAN side and the WAN"). The health check looks for honk's programs on each of them that exists.
- wg0 is the kernel's WireGuard device, without Ethernet headers like tailscale0, in the `wg` zone, which forwards to lan and wan (92-orbyt-services). It exists while `network.wg0.disabled` is 0, which the config push sets with the keys.
- The entry's first rule keeps DNS to a private address native (honk-datapath D4); a lifeline rule sends UDP from each WireGuard interface's listen port direct (honk-router-traffic D2).
- The firmware's settings bind honk's DNS listener with `bind: '127.0.0.1:5353'`, which honk takes as UDP alone. dnsmasq's server is `127.0.0.1#5353`, `strictorder`, then the WAN's resolvers (r4s-ebpf-datapath D7).

## Goals / Non-Goals

**Goals:**
- One proxy for every network the router routes: the LAN, the containers, the tailnet, WireGuard.
- Every DNS query dnsmasq forwards reaches honk, whatever its transport.

**Non-Goals:**
- A way home with the line's address: an owner who wants one sends `sip(10.0.80.0/24)` direct in the configuration.
- Changing dnsmasq's fallback to the WAN's resolvers while honk does not answer (default-config-polish A): a private configuration may drop it.

## Decisions

### D1. wg0 joins the LAN side

`HONK_LAN` names wg0 after tailscale0. honk's `_l3` programs take it, as they take tailscale0. Nothing else changes: the zone and its forwarding stay, since honk's direct verdicts leave through the kernel's forwarding; WireGuard's own packets stay direct by their port; a peer's queries to 10.0.80.1 stay dnsmasq's by the entry's rule; the health check covers wg0 while it exists.

Alternatives considered: a rule in the template sending `sip(10.0.80.0/24)` through the proxy (wg0's traffic would still never reach honk, which sees only what its interfaces carry); binding only when the configuration asks (one more switch for what is the router's one proxy).

### D2. The listener takes TCP

`bind: 'tcp+udp://127.0.0.1:5353'`: honk's TCP and UDP listeners on the one address and port. dnsmasq needs no change: its server address serves both transports. The listener stays on the loopback address (network/dns, "Proxy DNS port not exposed").

## Risks / Trade-offs

- [A WireGuard peer that relied on the line's address] → its traffic now follows the rules; the proposal names the rule that brings the old behaviour back for that subnet.
- [honk down] → wg0's traffic goes direct through the kernel, as the LAN's does: honk's absence is the firmware's direct fallback for every bound interface (network/transparent-proxy).
