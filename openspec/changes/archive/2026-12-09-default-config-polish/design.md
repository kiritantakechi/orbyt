# Design

## Context

- honk reads a configuration in dae's syntax inside an entry the init writes (honk-datapath D4): the entry's rules first (DNS to a private address native, the router's lifelines direct, honk-router-traffic D2), then the configuration, then the firmware's settings (`lan_interface`, `wan_interface: auto`, `data_dir`, the DNS listener on 127.0.0.1:5353, the native API's token mode). config-push validates a configuration with the init's `check`, which runs `honk-core check` on that entry.
- The image installs `feed/net/honk/files/config.dae` as `/etc/honk/config.dae`; config-init started the private repository with `scripts/config-init.d/honk/config.dae`, a second template of the same content in other words. Both held only `global { log_level }` and `routing { fallback: direct }`. With no `dns` section honk resolves through its built-in upstream, `udp://223.5.5.5:53`; with no `bootstrap_resolver` it resolves its nodes' names through the first nameserver of resolv.conf, which is dnsmasq.
- dnsmasq asks honk's listener first and the WAN's resolvers after it, `strictorder` (r4s-ebpf-datapath D7). Since honk binds the WAN, a non-`must` packet to port 53 that leaves through it is taken into honk's DNS, dnsmasq's fallback queries among them.
- OpenWrt's log service starts logd with `-S <log_buffer_size>`, and with `log_size` when that is unset; `92-orbyt-services` sets `log_size` to 65536 KiB for the log file on the data disk.
- The image sets no time zone; base-files' default is UTC (`GMT0`). The daily jobs are crontab lines in local time: `17 3` (orbyt-snap) and `43 4` (orbyt-sync).
- The `wg` and `tailscale` zones (92-orbyt-services) reject input; podman's package opens port 53 from its zone with `Allow-DNS-podman`. A tailnet device reaches the router's LAN address through the subnet route on `tailscale0`, so the router's input from it is the `tailscale` zone's.
- base-files names the system OpenWrt, which `89-orbyt-hostname` turns into `orbyt`; ksmbd's configuration describes its server as "Ksmbd on OpenWrt", which Windows shows beside the share.
- qosify's configuration shapes the WAN's upload at `bandwidth_up 100mbit`; `91-orbyt-datapath` sets cake's overhead and diffserv4 but no rate, which is the line's and so the owner's.
- dropbear takes passwords and keys. config-push logs in with a key alone, and the image test's harness puts its key in `authorized_keys`.

## Goals / Non-Goals

**Goals:**
- One honk template, which honk's check takes, and which shows where the nodes go and what changes once there are some, without the image holding any.
- What a template leaves to honk's built-in behaviour, the template states.
- A router whose defaults serve its owner on the first boot: names resolve on every path, the log costs no more memory than it needs, the daily jobs run at night, every name it shows is Orbyt's.
- A private repository whose skeleton holds every setting that is the owner's and that a router needs before it serves: the time zone, the upload rate, how SSH logs in.

**Non-Goals:**
- A preinstalled node, subscription or rule set beyond direct: the image stays without the configuration (network/transparent-proxy, "Configuration management").
- Rules that need geodata (`geoip: cn`, `geosite: cn`): the image ships none, and they match nothing until honk has fetched it; they stay in commented lines.
- VPN peers reaching the containers, Tailscale advertising the containers' subnet, traffic accounting counting the containers: each is a choice of the owner's, not a default.
- A time zone, an upload rate or SSH by key alone in the image: each is the owner's, so it lives in the private repository.

## Decisions

### D1: The image's template is config-init's

config-init copies `feed/net/honk/files/config.dae` into the new repository, where sops encrypts it as `honk/config.dae.enc`; `scripts/config-init.d/honk/` goes. A change to the template then reaches both places, and the image test's check of the template covers what a new repository starts with.

### D2: What the template says

- `bootstrap_resolver: '223.5.5.5:53'`: honk resolves its nodes' names direct. Through dnsmasq it would ask itself first.
- `dns`: one upstream, `alidns`, `udp://223.5.5.5:53 -> direct`, and `fallback: alidns`: what honk does without the section, written out.
- `routing`: `dip(geoip: private) -> direct(must)` first: the LAN, the containers, WireGuard and the tailnet stay direct whatever a later rule says, as in honk's and dae's own examples. `geoip: private` is built in.
- `dial_mode: domain++`, the maintainer's choice over honk's default `domain`: a connection honk takes in is routed again by its sniffed domain, unchecked against the domain's addresses, and a node dials the domain. Domain rules then hold for a client that resolved the name elsewhere (DNS over HTTPS), and the node resolves it where it is. `must` results and what the kernel keeps direct are never sniffed. `check_interval: 30s`, honk's default, in sight.
- An empty `node` section, a `proxy` group with `min_moving_avg` over every node, and commented lines: a share link, a subscription, an upstream abroad through the nodes, `qname(geosite: cn)` to alidns, and the mainland direct with everything else through the nodes. A group without nodes is accepted and routes nothing while no rule names it.

`honk-core check`, built in the cloud from the pinned release with the package's patches, accepts the template in the entry the init writes, and also its commented lines uncommented with one node and one subscription (warning only of the geodata not yet downloaded and the subscription not yet fetched).

Alternatives considered: daeuniverse's OpenWrt template, which proxies by default and names a subscription (the image must hold none); the empty `dns` section (an owner adding nodes would have to know honk's default upstream to split it).

### D3: dnsmasq is a lifeline

The entry's lifeline rule becomes `pname(udhcpc, odhcp6c, ntpd, dnsmasq) -> direct(must)`. dnsmasq's queries to the WAN's resolvers are the router's DNS while honk's does not answer; without the rule they go into honk's DNS, so the fallback fails with what it falls back from. Its queries to honk's listener are on the loopback and never pass honk's programs. daeuniverse's OpenWrt template has the same rule.

### D4: logd keeps 1 MiB in memory

`97-orbyt-log-buffer` sets `system.@system[0].log_buffer_size` to 1024 while it is unset: a default for one option (docs/conventions.md), so an upgrade brings it to a router that had none and keeps an administrator's value. 1 MiB holds a boot's messages many times over, which logd keeps until the data disk is mounted and the log file takes them; the file keeps the rest.

### D5: The time zone is in the skeleton

`scripts/config-init.d/uci/system.uci.tmpl` sets `zonename` to Asia/Taipei and `timezone` to its POSIX rule, `CST-8`, as LuCI's zone table has it. config-push pushes it as the `system` service: `reload_config` has the system's init write `/tmp/TZ`, which `/etc/TZ` links to and musl reads at each conversion, so crond and the log follow without a restart. honk reads the zone at its start. The tests of config-push and the upgrade drill check the zone and the clock's offset after an upgrade.

### D6: The VPNs' devices may ask the router's DNS

`98-orbyt-vpn-dns`, a batch with its own marker (`/etc/orbyt-vpn-dns`, kept by keep.d), adds `firewall.<zone>_dns` for `wg` and for `tailscale`: `Allow-DNS-<zone>`, from the zone, TCP and UDP to port 53, as podman's package does for its zone. It runs on a configuration whose zones exist, so a router upgraded from an image that made them gets the rules too, and gives no rule to a zone its owner removed. honk binds no WireGuard interface, and keeps a query from `tailscale0`, which it binds, native by its entry's first rule (DNS to a private address, honk-datapath D4): the queries reach dnsmasq. A WireGuard peer asks the router's tunnel address, 10.0.80.1; a tailnet device asks its LAN address, 10.0.0.1, through the subnet route, which the owner sets as the tailnet's DNS server for `lan` in Tailscale's admin console (split DNS).

Alternatives considered: a rule per zone in 92-orbyt-services, which made the zones (it runs on a fresh configuration only, so an upgraded router would get none); Tailscale's MagicDNS pointing at the router's tailnet address (`100.x`, which changes with the node and the tailnet).

### D7: The SMB server's description is Orbyt

`89-orbyt-hostname` becomes `89-orbyt-name` and also sets `ksmbd.@globals[0].description` to `Orbyt` while it holds ksmbd's `Ksmbd on OpenWrt`: a default for one option, as the hostname's is (orbyt-brand D3), so an upgraded router gets it and an administrator's description stays. Without ksmbd's configuration the line does nothing.

### D8: The skeleton holds the upload rate

`scripts/config-init.d/uci/qosify.uci.tmpl` sets `qosify.wan.bandwidth_up`, at qosify's own `100mbit`, with a comment that says to set it to about 90 % of the line's measured upload, so that the queue forms in the router, where cake keeps it short. The image cannot know the line; a template the owner must edit is where the rate is seen. The repeated push's test lists `qosify` among the services it pushes.

### D9: SSH by key alone

`scripts/config-init.d/uci/dropbear.uci.tmpl` sets `PasswordAuth` and `RootPasswordAuth` off. A router reaches the private repository's first push only through SSH with a key (config-push uses no password), so the key is in `authorized_keys` before the template takes effect, and the push that applies it is already logged in: dropbear's reload restarts the listener, and the sessions stay, the push's among them (D10). root's password still opens the web interface, where the key can be changed. Kept out of the image: a router that is flashed and not yet given a key would lock its owner out of SSH.

The tests: the repeated push lists `dropbear`; after an upgrade, config-push's test and the upgrade drill find `PasswordAuth` off.

### D10: dropbear's sessions outlive its restarts

Since procd's "service: clean up descendant processes for non-jail instances" (2026-10-15, in the pinned procd), an instance's exit kills every process in its cgroup, and dropbear's sessions are its children: the push that turned password logins off lost its own session at dropbear's restart, and the services after it went unpushed (run 48290797563, the R6S's `ops`). The fault is procd's, which gives a server whose sessions are its children no way to keep them, so the fix is there: procd's instance parameter `keep_descendants` leaves the processes an instance leaves in its cgroup, as systemd's `KillMode=process` does for sshd (patch 0058, meant for procd upstream), and dropbear's init sets it (patch 0059), which is what the init meant: it stops the listener alone and closes the sessions at shutdown. A jailed instance's still go.

Rejected: running the push's device half apart from its SSH session and polling for the result, which works around procd for one tool and leaves every other session ending at a restart; dropping `dropbear.uci.tmpl`, which drops the owner's choice.

The tests: config-push's suite pushes the skeleton, dropbear's settings among it, in one push, and a push that restarts dropbear goes on in its session while another session stays open (ops/config-push, "A push that restarts the SSH server").

## Risks / Trade-offs

- A configuration that splits traffic by the commented lines needs geodata, which honk downloads on its first start: until it has them, `geoip: cn` and `geosite: cn` match nothing, and the mainland's traffic goes through the nodes. → `docs/ops.md` says so.
- The DNS rules open dnsmasq to every WireGuard peer and every tailnet device the subnet route reaches, as the LAN's hosts are. They are the owner's devices; a tailnet shared with others is narrowed by Tailscale's ACLs.
- The upload rate in the skeleton is qosify's default until the owner sets it; a push of the unedited template changes nothing on the router. → The template's comment and `docs/ops.md` say how to measure and set it.
- SSH by key alone: an owner who loses the key reaches the router through the web interface with the password, or through the serial console. → `docs/ops.md` says where the key is added.
- Sessions that outlive dropbear's restarts also outlive `/etc/init.d/dropbear stop`, as they did before procd killed them; shutdown closes them (`killall dropbear`), and `/etc/init.d/dropbear killclients` closes them on demand.
- A private repository made before the change keeps its own honk configuration and has no time zone, upload rate or SSH template. → `docs/ops.md` describes the templates, and their lines can be copied.
