# Design

## Context

- honk-datapath D4 gave honk `lan_interface: br-lan, podman0, tailscale0` and `wan_interface: ''`, and its non-goals left out "honk on the WAN interface, its host-traffic interception or `wan_interface: auto`": the router's own traffic went direct. config-push refuses `lan_interface`, `wan_interface` and `data_dir` in the configuration, as the firmware sets them.
- Because of that, the release sync downloads in a container: `orbyt-sync` runs `fetch` with `podman run --network podman --rootfs repo/.root`, the router's own programs mounted read-only, so that the download enters honk from podman0 as a LAN host's would (r4s-release-pipeline D4). It waits for honk to hold podman0 and only then writes `.incoming/ready`, which `fetch` waits up to 120 s for before its first request (firmware-hygiene D3). The containers spec has a scenario named after that container ("A service's container ended"), which tests the netavark patch that keeps aardvark-dns alive after the service that started it ended.
- honk v0.1.0-beta.7 is still the newest release (daeuniverse/honk, 2026-11-25). With a WAN interface it attaches `wan_ingress` and `wan_egress` there (`_l3` on a device without link layer such as pppoe-wan), as tcx links appended after the others. `wan_egress` takes only what the host sends: forwarded packets (`ingress_ifindex` set), multicast and broadcast continue untouched, and so do packets of honk's own sockets, which carry its socket mark (0x100) or the classified mark. A proxied packet is redirected to `dae0`, and the reply comes back through the WAN's receive path (`BPF_F_INGRESS`) to the router's socket. `wan_ingress` only refreshes and learns flows: it continues the chain for every packet it does not drop. `auto` is the interface of the lowest-metric IPv4 default route, read again on every route change, so a redial's new pppoe-wan is bound when it carries the route. honk's routing has `pname()`, the basename of a socket's process's `argv[0]` (its thread name where the kernel gives no argv), recorded by its cgroup programs, which it attaches with or without a WAN interface.
- Two things honk does on a WAN do not fit the router as it is:
  - Its direct verdict on the WAN egress, and its passes of packets with its own marks, return `TC_ACT_OK`, which ends the tcx chain (honk's datapath design: "Mark writers return `TC_ACT_OK` … and terminate the chain"). qosify appends its classifiers with `BPF_F_AFTER` too, so which of the two runs first depends on which attached first; with qosify after honk, qosify never sees the router's direct traffic or honk's connections to its nodes, and qosify on `clsact` (network/tc-hook-order, a kernel without tcx) never sees them whatever the order, as the kernel runs the legacy filters only after a tcx chain that continued.
  - It writes `net.ipv6.conf.<wan>.accept_ra=2` for every WAN root, once when the device appears and again a second later, so that the kernel keeps taking router advertisements after honk pins `all.forwarding=1`. OpenWrt has forwarding on already and handles the WAN's advertisements in user space: odhcp6c reads them and netifd installs the addresses and routes it reports (neither writes `accept_ra`). With 2, the kernel would add SLAAC addresses and an RA default route on pppoe-wan beside netifd's own, a second owner of the WAN's IPv6.

## Goals / Non-Goals

**Goals:**
- The router's own traffic split by the configuration's rules as the LAN's is, through honk's own datapath, with no second mechanism beside it.
- What the router needs to stay online, on time and reachable for its administrator stays direct whatever the configuration says.
- What exists only because the router's traffic went direct goes: the sync's container, its root, its readiness handshake and the dependency on podman.
- qosify, einat and the WAN's IPv6 behave as before.

**Non-Goals:**
- Letting the configuration choose the WAN interface: it stays the firmware's, and config-push keeps refusing `wan_interface`.
- Exempting the router's other clients (DDNS, ACME, apk, the sync): they follow the rules, which is the point of the change.
- A WAN that is not the default route's (a second uplink, policy routing): Orbyt has one WAN.
- Submitting the patches upstream (they stay `Pending` until the maintainer decides).

## Decisions

### D1: honk binds the default route's interface

The firmware's settings say `wan_interface: auto`. honk then binds pppoe-wan while it carries the default route, binds the new pppoe-wan a redial makes, and binds nothing while there is no default route. On the LAN side it binds a bridge's ports with the bridge, as it did before; the Ethernet port PPPoE runs on is no LAN-side port and stays unbound. The router's TCP and UDP out of the WAN are routed by the same rules as the LAN's, after the firmware's own (D2): a proxied connection is taken into honk and dialed through the node, a direct one leaves as before. Connections that come in from the WAN to the router are answered direct: honk's `wan_ingress` records them, and its `wan_egress` passes their replies.

Alternatives considered: `wan_interface: pppoe-wan` (the PPPoE device's name; `auto` names whatever carries the default route, the same route the router's traffic takes); a TPROXY rule in the firewall's output chain with policy routing (a second datapath beside honk's, which the maintainer asked not to patch in).

### D2: The router's lifelines go direct

The entry the init writes gains rules ahead of the configuration's, beside the rule for DNS to private addresses (honk-datapath D4):

```
pname(udhcpc, odhcp6c, ntpd) -> direct(must)
pname(tailscaled, cloudflared) -> direct(must)
l4proto(udp) && sport(51820) -> direct(must)
```

- The DHCP clients and the time sync keep the router online and its clock right, which TLS to the proxy's nodes needs: a proxy that is down or not yet trusted must not cut the router off or leave it without time.
- The Tailscale daemon and the Cloudflare tunnel's connector are remote access to the router. Direct, they do not depend on the proxy, so an administrator away from home can still mend a configuration that broke it; Tailscale also needs its own address for its peer-to-peer paths.
- WireGuard is the kernel's: its socket has no process for `pname()`. Its packets leave from the listen port, so the rule names the `listen_port` of every `proto wireguard` interface in the network configuration (51820 is the image's `wg0`). A WireGuard interface without one, a client on a random port, follows the rules. A change of the network configuration reloads honk, which takes the new rules or, unchanged, does nothing: procd's trigger on the network configuration fires on the change `reload_config` reports, as LuCI's apply does, and the config push, whose reload of the network reports none, reloads honk after it. A flow honk has already decided keeps its route, so a port takes effect for the flows that start after honk's reload.

Everything else the router sends follows the configuration's rules, the DDNS updater, ACME's client, apk and the sync among them. honk's own connections (its nodes, its DNS upstreams, its subscriptions) carry its socket mark and are never taken (D3 keeps that).

Alternatives considered: a `pname()` rule for every daemon of the image (the rules would say what the configuration should); the WireGuard port fixed at 51820 (wrong as soon as the port is changed).

### D3: honk's WAN passes continue the tcx chain (honk patch 009)

On the WAN egress, honk's pass verdicts return `TC_ACT_UNSPEC`, tcx's "next": the direct verdict, after it writes the packet's mark as before, and the passes of packets that carry honk's socket mark or the classified mark. Redirects and drops are unchanged, and so is every LAN verdict. qosify then classifies the router's direct traffic and honk's connections to its nodes whichever of the two attached first, and qosify on `clsact` still runs (network/tc-hook-order, "Pass-through returns continue the chain"). On the egress the packet has been routed: the mark honk writes steers no route, and the programs that a terminating verdict skips are the device's own classifiers and filters. A program after honk's that takes the host's traffic would have to honour honk's socket mark itself; tc-hook-order allows none on Orbyt's WAN.

The patch changes honk's datapath design (English and Chinese) and the eBPF tests that expect `TC_ACT_OK` there.

### D4: honk leaves a WAN's accept_ra of 0 alone (honk patch 010); the firmware turns it off

honk raises `accept_ra` to 2 only where it is not 0. Its write exists to keep the advertisements forwarding would make the kernel ignore; an interface at 0 takes none from the kernel either way, so forwarding takes nothing from it, and 0 is an administrator's or a daemon's choice to leave advertisements to user space. honk's global reference (English and Chinese) says so; a unit test covers the choice.

The firmware sets `net.ipv6.conf.default.accept_ra=0` (`/etc/sysctl.d/20-honk.conf`, in honk's package): pppoe-wan is made anew by every dial and takes the default. Nothing on OpenWrt uses the kernel's handling of advertisements: forwarding is on for every interface, which makes the kernel ignore them at 1 as at 0, and odhcp6c reads them itself.

Alternatives considered: a configuration key to turn honk's write off (a new setting upstream, where the value 0 already says it); writing 0 back after honk (a race against honk's second write, every dial).

### D5: The sync downloads on the router

`orbyt-sync` runs `fetch` itself, into `repo/.incoming`, with `repo/releases` to look up what it has. While honk is enabled, it first waits up to 120 s for honk's programs on the default route's interface, and fails without a request if they do not come: a release must come through the proxy when there is one (release/device-sync). The checks after the download are unchanged: nothing `fetch` writes is trusted, and the release is made of copies of what verified. `fetch` loses its wait for `.incoming/ready`; its paths are arguments as before. The container's root, `repo/.root`, goes at the next sync, and the package no longer depends on podman.

The container was no confinement the design relied on: r4s-release-pipeline D4 wanted it for the route, and "the container does not need to be trusted" because the host verifies. `fetch` is the router's own program, as apk and the DDNS updater are.

The containers spec's requirement keeps what it guards, the netavark patch: `orbyt-containers apply`, the Pods' own service, also ends once its Pods run, and aardvark-dns must outlive it. The requirement is renamed after it, "A container restarted after the service that started it ended".

### D6: The health check covers the WAN

honk's check also requires its WAN programs on the default route's interface, when there is one. `honk.sh` gains `honk_wan`, that interface, and `honk_holds <device> [lan|wan]`; the sync uses both.

### D7: Tests

- network/transparent-proxy: honk's programs on pppoe-wan and after a redial; a router command to a proxied target leaves through the node, one to a direct target direct, over IPv4 and IPv6; each lifeline's process name and the WireGuard port go direct under a configuration that proxies everything (uclient-fetch under the lifeline's name, by a link, stands in for the daemon: `pname()` reads the basename of `argv[0]`; the router dials a WireGuard peer on the emulated internet, which sees where the router's packets come from); a changed listen port, honk reloaded before the interface comes back on it; pppoe-wan's `accept_ra` stays 0 with wan6 configured; the health check fails without a WAN program; the router falls back to direct when honk stops.
- network/tc-hook-order: einat's program first, then qosify's and honk's in either order; qosify's egress classifier counts the router's direct traffic with honk on the WAN.
- release/device-sync: the sync through the proxy with the router blocked from GitHub, shown blocked by a lifeline's direct path; the sync waits for honk's WAN programs, and says so.
- services/containers: the network's DNS outlives the Pods' own service, which starts the Pods and ends.
- The datapath helpers wait for honk on pppoe-wan wherever honk runs (a dial, a redial, honk's start).

### D8: honk drops pooled connections from an address the host lost (honk patch 011)

honk keeps connections to its nodes in a pool: bare ones, connected to the node, for 60 s, and ready ones, whose handshake to a target is done, for 30 s after their last use. A connection keeps the local address it was dialed from. A redial gives pppoe-wan a new address, and a pooled connection from the old one sends nothing more: the kernel finds no route from that source and only retransmits, while the socket shows neither an error nor the node's close, so honk's checks before reuse keep it. The first flow that took it, the router's or the LAN's, waited out its timeout (PR run 47833075294, R4S: the router's fetch of a proxied target shortly after a redial failed). On the network change its interface watcher reports, honk now drops every pooled connection whose local address the host no longer has (`getifaddrs`); one whose address cannot be read stays. honk's outbound design (English and Chinese) says so; unit tests cover the drop.

Alternatives considered: restarting honk on every redial (drops every flow and the DNS cache for a pool's sake); disabling the pool (`HONK_POOL_DISABLE`: a round trip more for every proxied flow); a check of the local address at each reuse (a syscall per flow for an event that comes with a notice of its own).

## Risks / Trade-offs

- [honk's `wan_ingress` runs for every packet the WAN receives, forwarded ones too: a parse and a flow-state lookup each] → the cost of taking the router's own traffic. The emulator's suites show behaviour, not throughput; the maintainer measures on a board.
- [A proxy that is down blackholes what the rules send to it from the router, as it does for the LAN] → the lifelines keep the router online and reachable; stopping honk sends everything direct.
- [With ingress shaping configured, the replies of the router's proxied connections enter the WAN's ingress twice, from the node and handed back by honk, and qosify counts them twice] → the router's own proxied downloads only; the LAN's traffic is counted once.
- [With ingress shaping configured and qosify's classifier first, qosify hands the WAN's packets to its ifb before honk's `wan_ingress` sees them] → honk then learns no inbound UDP flow to the router, and the replies to such a flow follow the rules; the router's own UDP servers (WireGuard, Tailscale) go direct by D2 whatever.
- [`pname()` without kernel argv capture falls back to the thread's name] → the lifelines' names are their processes' thread names too.
- [A WAN that is an Ethernet device present at boot, a DHCP WAN, keeps the kernel's `accept_ra` of 1, which honk raises to 2 as upstream does] → Orbyt's WAN is PPPoE (r4s-ebpf-datapath D7), whose device every dial makes anew with the default of 0; a DHCP WAN would need its own line in the sysctl file.
- [Patches 009, 010 and 011 change documented upstream behaviour] → each in the form upstream could take, with its tests and documents; `Pending` until the maintainer decides.
