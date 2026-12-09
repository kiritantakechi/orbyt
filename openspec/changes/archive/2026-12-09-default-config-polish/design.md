# Design

## Context

- honk reads a configuration in dae's syntax inside an entry the init writes (honk-datapath D4): the entry's rules first (DNS to a private address native, the router's lifelines direct, honk-router-traffic D2), then the configuration, then the firmware's settings (`lan_interface`, `wan_interface: auto`, `data_dir`, the DNS listener on 127.0.0.1:5353, the native API's token mode). config-push validates a configuration with the init's `check`, which runs `honk-core check` on that entry.
- The image installs `feed/net/honk/files/config.dae` as `/etc/honk/config.dae`; config-init started the private repository with `scripts/config-init.d/honk/config.dae`, a second template of the same content in other words. Both held only `global { log_level }` and `routing { fallback: direct }`. With no `dns` section honk resolves through its built-in upstream, `udp://223.5.5.5:53`; with no `bootstrap_resolver` it resolves its nodes' names through the first nameserver of resolv.conf, which is dnsmasq.
- dnsmasq asks honk's listener first and the WAN's resolvers after it, `strictorder` (r4s-ebpf-datapath D7). Since honk binds the WAN, a non-`must` packet to port 53 that leaves through it is taken into honk's DNS, dnsmasq's fallback queries among them.
- OpenWrt's log service starts logd with `-S <log_buffer_size>`, and with `log_size` when that is unset; `92-orbyt-services` sets `log_size` to 65536 KiB for the log file on the data disk.
- The image sets no time zone; base-files' default is UTC (`GMT0`). The daily jobs are crontab lines in local time: `17 3` (orbyt-snap) and `43 4` (orbyt-sync).
- The `wg` zone (92-orbyt-services) rejects input; podman's package opens port 53 from its zone with `Allow-DNS-podman`.

## Goals / Non-Goals

**Goals:**
- One honk template, which honk's check takes, and which shows where the nodes go and what changes once there are some, without the image holding any.
- What a template leaves to honk's built-in behaviour, the template states.
- A router whose defaults serve its owner on the first boot: names resolve on every path, the log costs no more memory than it needs, the daily jobs run at night.

**Non-Goals:**
- A preinstalled node, subscription or rule set beyond direct: the image stays without the configuration (network/transparent-proxy, "Configuration management").
- Rules that need geodata (`geoip: cn`, `geosite: cn`): the image ships none, and they match nothing until honk has fetched it; they stay in commented lines.
- VPN peers reaching the containers, Tailscale advertising the containers' subnet, traffic accounting counting the containers: each is a choice of the owner's, not a default.
- A time zone in the image: it is the owner's, so it lives in the private repository.

## Decisions

### D1: The image's template is config-init's

config-init copies `feed/net/honk/files/config.dae` into the new repository, where sops encrypts it as `honk/config.dae.enc`; `scripts/config-init.d/honk/` goes. A change to the template then reaches both places, and the image test's check of the template covers what a new repository starts with.

### D2: What the template says

- `bootstrap_resolver: '223.5.5.5:53'`: honk resolves its nodes' names direct. Through dnsmasq it would ask itself first.
- `dns`: one upstream, `alidns`, `udp://223.5.5.5:53 -> direct`, and `fallback: alidns`: what honk does without the section, written out.
- `routing`: `dip(geoip: private) -> direct(must)` first: the LAN, the containers, WireGuard and the tailnet stay direct whatever a later rule says, as in honk's and dae's own examples. `geoip: private` is built in.
- `dial_mode: domain` and `check_interval: 30s`, honk's defaults, so that the two settings an owner tunes first are in sight.
- An empty `node` section, a `proxy` group with `min_moving_avg` over every node, and commented lines: a share link, a subscription, an upstream abroad through the nodes, `qname(geosite: cn)` to alidns, and the mainland direct with everything else through the nodes. A group without nodes is accepted and routes nothing while no rule names it.

`honk-core check`, built in the cloud from the pinned release with the package's patches, accepts the template in the entry the init writes, and also its commented lines uncommented with one node and one subscription (warning only of the geodata not yet downloaded and the subscription not yet fetched).

Alternatives considered: daeuniverse's OpenWrt template, which proxies by default and names a subscription (the image must hold none); the empty `dns` section (an owner adding nodes would have to know honk's default upstream to split it).

### D3: dnsmasq is a lifeline

The entry's lifeline rule becomes `pname(udhcpc, odhcp6c, ntpd, dnsmasq) -> direct(must)`. dnsmasq's queries to the WAN's resolvers are the router's DNS while honk's does not answer; without the rule they go into honk's DNS, so the fallback fails with what it falls back from. Its queries to honk's listener are on the loopback and never pass honk's programs. daeuniverse's OpenWrt template has the same rule.

### D4: logd keeps 1 MiB in memory

`97-orbyt-log-buffer` sets `system.@system[0].log_buffer_size` to 1024 while it is unset: a default for one option (docs/conventions.md), so an upgrade brings it to a router that had none and keeps an administrator's value. 1 MiB holds a boot's messages many times over, which logd keeps until the data disk is mounted and the log file takes them; the file keeps the rest.

### D5: The time zone is in the skeleton

`scripts/config-init.d/uci/system.uci.tmpl` sets `zonename` to Asia/Taipei and `timezone` to its POSIX rule, `CST-8`, as LuCI's zone table has it. config-push pushes it as the `system` service: `reload_config` has the system's init write `/tmp/TZ`, which `/etc/TZ` links to and musl reads at each conversion, so crond and the log follow without a restart. honk reads the zone at its start. The tests of config-push and the upgrade drill check the zone and the clock's offset after an upgrade.

### D6: WireGuard's peers may ask the router's DNS

`98-orbyt-vpn-dns`, a batch with its own marker (`/etc/orbyt-vpn-dns`, kept by keep.d), adds `firewall.wg_dns`: `Allow-DNS-wg`, from `wg`, TCP and UDP to port 53, as podman's package does for its zone. It runs on a configuration whose `wg` zone exists, so a router upgraded from an image that made it gets the rule too, and leaves alone one whose owner removed the zone. honk binds no WireGuard interface, so the peer's queries reach dnsmasq.

## Risks / Trade-offs

- A configuration that splits traffic by the commented lines needs geodata, which honk downloads on its first start: until it has them, `geoip: cn` and `geosite: cn` match nothing, and the mainland's traffic goes through the nodes. → `docs/ops.md` says so.
- The DNS rule opens dnsmasq to every WireGuard peer, as the LAN's hosts are. A peer is a device of the owner's.
- A private repository made before the change keeps its own honk configuration and has no time zone. → `docs/ops.md` describes `system.uci.tmpl`, and the template's lines can be copied.
