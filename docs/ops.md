# Operating the router

The router's own configuration and secrets live in a private repository of their own, encrypted, and reach the router with `config-push` (r4s-release-pipeline D6). The image carries none of them, so a new slot gets them from the upgrade's backup and a new router gets them from a push.

## A new router

1. Write the factory image to the board's boot disk ([install.md](install.md)) and boot it. It answers at 10.0.0.1, `orbyt.internal` by name, and hands the LAN 10.0.0.100 to 10.0.0.249, each host named `<host>.internal` by the name it gives with its lease; the WAN has no PPPoE account until the push brings one.
2. From a computer on a LAN port, open `http://10.0.0.1`. root has no password yet: set one under System → Administration → Router Password, and add the public half of the key the push logs in with under SSH-Keys on the same page. Once the push is through, SSH takes that key alone (`uci/dropbear.uci.tmpl`).
3. Plug in the USB SSD and set it up as the data disk under Services → Data disk, or with `orbyt-data init` ([services.md](services.md)).
4. Make the private repository (below) and put the router's own settings in it: the PPPoE account and the other secrets, the upload rate in `uci/qosify.uci.tmpl`, the proxy's subscriptions and nodes in `proxy/nodes.toml.enc`.
5. Pin the router's host key (Pushing, below), then push. The WAN dials, and the proxy starts, now and at every boot.

Back up the age key (below) as soon as `config-init` has made it.

## The private repository

`just config-init` makes it: a git repository, outside this one, with the skeleton of `scripts/config-init.d`. The examples keep the two side by side under `~/Projects`: this repository in `~/Projects/orbyt`, the private one in `~/Projects/orbyt-config`.

```sh
just config-init ~/Projects/orbyt-config
export ORBYT_CONFIG_DIR="$HOME/Projects/orbyt-config"
```

The variable is spelled with `$HOME` so that the line works in fish as in a POSIX shell: fish expands `~` only at the start of a word. Set it for good in the shell's startup file (`set -Ux ORBYT_CONFIG_DIR ~/Projects/orbyt-config` once, in fish).

| Path | Holds |
|---|---|
| `.gitignore` | everything ignored but the paths in this table, so a decrypted file or an editor's backup is never committed (release-chain-hardening D7) |
| `.sops.yaml` | the age recipient every file is encrypted for |
| `known_hosts` | the router's SSH host key, which every push checks (`just config-trust`, below) |
| `secrets/secrets.enc.yaml` | the credentials, encrypted: `pppoe.username`, `pppoe.password`, `wireguard.private_key`, `tailscale.auth_key`, `tailscale.login_server`, `smb.users` (a list of `name` and `password`), `cloudflare.api_token`, `cloudflare.tunnel_token` |
| `proxy/*.toml.enc` | the proxy's model, encrypted, since its subscriptions, nodes and API token are secrets: every file, whatever its name, is a part of one model (below). It starts as the firmware's, a file for each concern: `nodes.toml.enc`, `groups.toml.enc`, `route.toml.enc` and `dns.toml.enc`. It has no key for what the firmware sets: a key it does not know stops the push, naming its file and line. A plain `proxy/*.toml` stops the push too |
| `uci/<config>.uci.tmpl` | uci batches; `@path@` is the secret at that path, e.g. `set network.wan.password='@pppoe.password@'`. `network.uci.tmpl` holds the PPPoE account and WireGuard's key, `ddns.uci.tmpl` the two dynamic DNS services, off until their records are named, `acme.uci.tmpl` the router's certificate, off until it is named, `cloudflared.uci.tmpl` the connector to a Cloudflare Tunnel, off until the tunnel is made (`docs/services.md`), `dropbear.uci.tmpl` SSH by key alone, `qosify.uci.tmpl` the upload rate cake shapes the WAN to, qosify's 100mbit until it is set to about 90 % of the line's measured upload, `system.uci.tmpl` the time zone, Asia/Taipei, which the log's times and the daily jobs follow (without it the router keeps UTC) |
| `pods/*.yaml.enc` | Pod declarations, encrypted, as a Pod's environment often holds a secret; a `<pod>.options` beside one where it needs them. A plain `pods/*.yaml` stops the push |

Edit an encrypted file with sops, which decrypts it into a temporary file for the editor and encrypts it again, and commit as usual:

```sh
sops ~/Projects/orbyt-config/secrets/secrets.enc.yaml
sops ~/Projects/orbyt-config/proxy/nodes.toml.enc
sops ~/Projects/orbyt-config/pods/torrent.yaml.enc
```

A new Pod is encrypted from a file outside the repository, as a whole file, as the proxy's model is:

```sh
cd ~/Projects/orbyt-config
sops encrypt --filename-override pods/torrent.yaml.enc ~/torrent.yaml >pods/torrent.yaml.enc
```

Nothing goes in as plain text: the `.gitignore` admits only the paths above, and gitleaks finds nothing in the history (`gitleaks git ~/Projects/orbyt-config`).

### The proxy's model

The proxy is described once, for every backend it may run on, in TOML: `orbyt-proxy`, the proxy's engine, renders the selected backend's configuration from it whenever the backend starts or reloads, and every hour after fetching the subscriptions that are due (proxy-engine). A running backend takes the configuration only when it differs from the one it runs. On the router the model is `/etc/orbyt-proxy/*.toml`, the push's copy, or the firmware's while there is none (below); honk's `/etc/honk/config.dae` and sing-box's `/etc/sing-box/config.json` are what the engine rendered, rewritten at the next start: edit the model, never those files. `orbyt-proxy check` checks the model on the router without changing anything, and `orbyt-proxy render` writes the backend's configuration once the backend's own check passes it (`--backend` names another than the selected one).

A model may be one file or as many as you like, split as you like: a file for each concern, one for the secrets, one for each provider (proxy-chains D4). They are merged in the order of their names. A table is merged key by key, so `[general]` may be in each file that has something general to say. A `[[subscription]]`, a `[[group]]` or a `[[dns.server]]` is known by its `name`: one named in two files is one, each file giving the keys it knows. `[[node]]`s and rules are taken one after the other, so where a rule stands follows from its file's name and its place there. Every key can be in any file, and only the whole has to be complete: a value that two files set is refused, naming the second, and one that no file sets, naming its entry. Any other mistake names its entry, or the file and the line of one without a name.

| Table | Keys |
|---|---|
| `[general]` | `log_level` (error, warn, info, debug, trace; info), `check_url` (the URL each node's health check asks), `check_interval` (`30s`, `10m`, `1h`), `bootstrap_resolver` (an address, port 53 unless named: where the engine resolves the subscriptions' hosts and the backend its nodes' names, direct) |
| `[[subscription]]` | `name`, `url` (http or https), `interval` (how often it is fetched: `24h` unless set, `1m` at least), `user_agent` (for a provider that answers by client) |
| `[[node]]` | `link`, a share link (ss, vmess, vless, trojan, anytls, hysteria2 or hy2, hysteria, tuic, juicity, socks5, socks4 or socks4a; what each backend dials of them is below), and `name`, which the link's fragment gives otherwise |
| `[[group]]` | `name`; `policy`, `urltest` (the node of the lowest latency, within `tolerance` ms of the one chosen) or `selector` (the `default`, until someone picks another), `selector` unless set; `nodes`, filters of nodes; `via`, the group those nodes are dialed through (`direct`, from the router, unless set; Chains, below); `members`, other groups, `direct` and `block`, after the nodes; `default`; `fallback`, the group, `direct` or `block` that takes the traffic while the group has nothing to choose |
| `[route]` | `final`, where what no rule takes goes (`direct` unless set), and `[[route.rule]]`s, in order |
| `[dns]` | `prefer` (`ipv4` or `ipv6`: honk answers the LAN's queries for the other family with no address when the name has one of the preferred; sing-box answers both, and only orders the addresses it dials itself), `final` (the server of a name no rule takes; the first server unless set), `[[dns.server]]`s (`name`, `address` as `udp://`, `tcp://`, `tcp+udp://`, `tls://`, `https://`, `h3://` or `quic://`, `via`, the group a server is asked through, `direct` unless set) and `[[dns.rule]]`s (names as a route rule's, `type`, the query types, and `to`, a server or `reject`) |
| `[api]` | the backend's API, off without it: `listen`, `secret` (16 characters at least, the token every request needs), `ui` (true serves the backend's web UI: honk's doona, sing-box's dashboard), `allowed_hosts` (the names a TLS proxy, such as a tunnel's public hostname, serves the API under) |
| `[geodata]` | `via`, the group the backend fetches `geoip` and `geosite` data through (`direct` unless set) |

A filter of `nodes` takes the nodes `from` the subscriptions it names and `own` (the `[[node]]`s), all of them unless set, whose name matches the regular expression `name` and not `exclude`; a node a group's filters take more than once counts once. The engine selects them itself, and names each in the backend's configuration: nodes are named as their links name them, a name taken already gets ` 2`, ` 3` after it, and a node whose link is another's, name and all, is dropped. A group that nothing is left for sends its traffic to its `fallback`, `block` unless set. Nodes that a backend cannot tell apart are one there, by the last name, in every group that takes any of them, as a provider's notes copy the link of a node that follows them: to sing-box those whose outbounds are the same, to honk those of one server, user and transport, though they may differ in `fp`, `allowInsecure`, `ech`, the ports a Hysteria 2 server hops to or its congestion control.

A rule's keys are `domain` (the name), `domain_suffix` (the name and every name below it), `domain_keyword`, `domain_regex`, `geosite`, `ip` (addresses and prefixes), `geoip`, `port` (numbers and ranges, `"8000-8999"`), `source_ip`, `source_port`, `network` (`tcp` or `udp`), `process` (the router's own processes by name), and `unless`, a table of the same keys. A rule matches when each of its keys matches, a key when any of its values does, and not when anything in `unless` does; `to` is a group, `direct` or `block`. A rule decided by addresses, ports and processes alone that sends direct keeps the connection in the kernel, unsniffed, as long as no rule before it needs a name.

The firmware has a model of its own in `/usr/share/orbyt-proxy`, which the engine takes while `/etc/orbyt-proxy` has no file of one, and which the private repository starts with (`feed/utils/orbyt-daemons/files/orbyt-proxy/usr/share/orbyt-proxy`). The two are never merged, and the image puts nothing in `/etc/orbyt-proxy`, so an upgrade leaves your model as it was, whatever its files are called (proxy-chains D6). Without a node the firmware's sends everything direct, in the kernel, as the router does without the proxy. It holds what a model needs on this router: `bootstrap_resolver`, since the router's own resolver, dnsmasq, asks the proxy first; a resolver of the mainland, `alidns`, always direct; the private addresses (the LAN, the containers, WireGuard, the tailnet) direct as the first rule; and a group `proxy` of every node, which drops a new connection while no node answers (`fallback = "direct"` sends it direct instead). The lines under "With nodes", commented, split traffic for the mainland. `geoip` and `geosite` codes are MetaCubeX's meta-rules-dat, which the image does not ship: the backend starts without the lists, and a rule on a code matches nothing until its list is there. honk fetches its `.dat` files only while its API is on (below). sing-box fetches each code's rule-set from the `sing` branch through `[geodata] via` as it starts, again a minute after a fetch that failed, and keeps them in its cache.

A subscription is fetched direct, whatever the rules say: the engine resolves its host itself, at `bootstrap_resolver` or the WAN's resolvers, tries its IPv4 addresses and then its IPv6 ones, and its connections carry the proxy's bypass mark. A fetch has a minute, its redirects included. The engine keeps each subscription's last good list of links in `/etc/orbyt-proxy-cache`: a fetch that fails, whose answer breaks off, or whose answer lists no share link (the format of another client: set a `user_agent` the provider answers with links), leaves it as it is, and cron tries again within the hour. A push fetches every subscription anew. A node the selected backend cannot dial is left out, and named in the log with why (`logread -e orbyt-proxy`), and so is one with a part that cannot be read, such as a REALITY key that is none, since a backend refuses its whole configuration for some of them:

| Backend | Leaves out |
|---|---|
| sing-box | Juicity, VLESS encryption, ECH, the XHTTP, mKCP and QUIC transports, an HTTP header over TCP, every Shadowsocks plugin but obfs and v2ray's |
| honk | Hysteria 1, SOCKS 4, every transport but TCP, WebSocket, gRPC and XHTTP, an HTTP header over TCP, VMess with its certificate unchecked, every Shadowsocks plugin, and every Shadowsocks cipher but AES-GCM, ChaCha20-Poly1305 and those of 2022 |

### Chains

A group with `via` has its nodes dialed through another group (proxy-chains D1): the router reaches the node that the other group chooses, that one reaches this group's, and a server sees the address of the last.

```toml
[[group]]
name = "hk"
policy = "urltest"
nodes = [{ name = "HK|香港" }]

# The own nodes of these names, each through the node that hk chooses.
[[group]]
name = "us-isp"
nodes = [{ from = ["own"], name = "^US-ISP" }]
via = "hk"
```

The nodes of either group may be a subscription's or your own, and rules, DNS servers and other groups name `us-isp` as they name any group. `via` is for the group's own `nodes`: its `members` go their own way, so a group may choose between a chain and a node dialed from the router. The group on the way may have a `via` itself, for a chain of three nodes or four. A model whose groups reach themselves, whose chains are longer than four nodes or whose groups nest more than eight deep is refused with either backend, since honk goes no further. In the backend's configuration, its web UI and the log, a node behind a group is `<node> via <group>`.

sing-box dials any node it knows behind any other. honk does not, and refuses its whole configuration for one that it cannot; the engine leaves such a node out of the group with `via`, and names it in the log and on the page with the reason, as `US-ISP-01 via hk (no VLESS flow behind another node)`. It never dials it from the router in place of the chain. On honk these do not go behind another node:

- AnyTLS;
- VLESS with a flow (XTLS Vision), encryption or multiplexing;
- XHTTP, with any protocol;
- a node whose ECH configuration honk has to look up, and a VMess or VLESS link of the old form, in base64 as a whole;
- Hysteria 2, TUIC and Juicity, unless every node that may be before them carries UDP: VMess and VLESS with `udp=0` do not, and Shadowsocks, SOCKS5 and AnyTLS do only as the first of the chain.

Where the two differ besides:

| | sing-box | honk |
|---|---|---|
| A `urltest` group with `via` | measures each node through the whole chain | measures the way as far as the node before, and so cannot tell nodes behind one group apart |
| UDP | goes through when each node on the way carries it | goes through when the last node is Trojan, VLESS or one over QUIC; behind another node, Shadowsocks, SOCKS5 and VMess carry TCP alone |
| A node that a group has the router dial too | is reached either way by itself | is tested from the router; while that fails, honk takes the node for down behind another too, so keep a node that the router cannot reach out of the groups without `via` |

### What the proxy's rules route

The model's rules route the router's own traffic as they route the LAN's (honk-router-traffic, sing-box-backend): honk holds the interface of the default route, `pppoe-wan`, sing-box routes the router's traffic into its TUN, `sing-box0`, and a connection the router opens to a target the rules send through the proxy leaves through the backend, `orbyt-sync`'s downloads, apk, the DDNS updater and ACME's client among them. Its own connections, to its nodes and DNS upstreams, never come back to it. The firmware's rules come before the model's, and send direct whatever it says what keeps the router online and reachable while the proxy is not. honk knows each by its program; sing-box knows `ntpd`, `dnsmasq` and `cloudflared` by their users, `tailscaled` by its program, and the DHCP clients by their ports (UDP from 68 to 67 and from 546 to 547):

| Direct | Why |
|---|---|
| `udhcpc`, `odhcp6c`, `ntpd` | its addresses and its clock, which TLS to the nodes needs |
| `dnsmasq` | its queries to the WAN's resolvers, which it asks after the proxy: the router's DNS while the proxy's does not answer |
| `tailscaled`, `cloudflared` | remote access to the router that does not depend on the proxy |
| WireGuard's own packets | WireGuard is the kernel's, with no process to name: `wg0` marks its packets with the proxy's bypass mark (`option fwmark '0x100'`, `ORBYT_PROXY_BYPASS_MARK` in `/lib/functions/orbyt-proxy.sh`), as the backend marks its own connections, and the backend lets them leave as they are. A LAN host's packets from the same port go by the rules. Another WireGuard interface goes direct with the same option |

A model whose rules send everything through a node that is down cuts the router off from all but these, as it does the LAN; stopping the backend sends everything direct. Connections that come in from the WAN to the router are answered direct.

### The proxy's API

honk's native API (and doona, its web UI) is off unless the model has an `[api]`, and the model has it only with a static token: it has no key for password login, which lets the first visitor create the administrator, for loopback access without a credential, or for writes to a configuration whose canonical copy is this repository. On the router the firmware's settings, which honk takes last, turn the three off whatever honk's configuration says. honk listens where `listen` says; fw4 rejects input from `wan`, `podman`, `wg` and `tailscale`, so only the LAN reaches it. A model with rules on geoip or geosite codes needs it on, with `ui` or without: honk fetches and updates its geodata only from the native API. A change of the API's settings takes effect when honk restarts, which a push does.

On sing-box the API is sing-box's own (gRPC, which a page calls as gRPC-Web), with the same token as its bearer token; `ui` serves its dashboard, SagerNet's own, at `/dashboard/`, and the address's other pages lead there. The firmware ships the dashboard (`/usr/share/sing-box-dashboard`, built from source) and sing-box serves it as it is: it downloads none and updates none. The dashboard shows the groups and their members, connections, logs and network tests; it can select a group's member, test latency and close connections, and cannot change the configuration or stop sing-box. The firewall keeps it to the LAN as it keeps honk's.

The address is the same for both backends, so a name that serves it shows the running backend's web UI. Behind a TLS proxy, such as a Cloudflare Tunnel's public hostname pointing at the API, the hostname goes in `allowed_hosts`: honk then takes requests for that Host and calls from a page at `https://<hostname>`, and sing-box takes calls from that page and from no other site's. A hostname that reaches the API from outside needs an access policy in front of it, such as Cloudflare Access, beside the token.

```toml
[api]
listen = "0.0.0.0:9527"
secret = "<a long random token>"
ui = true
# The hostname a TLS proxy serves the API under, if one does.
allowed_hosts = ["proxy.example.com"]
```

### The proxy's backend

One backend runs the proxy at a time: sing-box, the default, or honk (sing-box-default); both are supported alike, and CI runs the proxy's tests against each. `option backend` of `/etc/config/orbyt-proxy` selects it, on the router alone: the model names no backend, and a push keeps the selection. A backend not selected refuses to start, saying so in the log (`logread -e honk`). To switch, use Services → Proxy's switch, which asks first and names the nodes the other backend leaves out, or on the router:

```sh
orbyt-proxy use honk   # or: orbyt-proxy use sing-box
```

It renders the model for the new backend first, and changes nothing if that fails, naming why; then it selects the new backend, stops and disables the other, and leaves the new one starting at boot if either did, and running if either ran. The two never run at once: a backend's stop returns once it is gone. A switch that was cut short, as by a service that did not stop, is finished by the same command again. Every node the new backend cannot dial is named as it renders. The two behave alike wherever they can: the same nodes and groups, rules, DNS, lifelines and fallback to direct. Where they differ: sing-box takes a connection whose way a rule decides by its name, direct ones too, into its user space, where honk keeps a direct one in the kernel; its reload ends proxied connections; a `urltest` group whose nodes are all down keeps its first, so its connections fail where honk's take the group's `fallback`; and the traffic accounting counts what sing-box takes for the device it came from, where it does not see what honk takes (`docs/services.md`). sing-box cannot take a Multipath TCP connection, so its wrapper takes that option off the LAN's connections, which are plain TCP then. A crashed sing-box leaves nothing that sends traffic to it: its wrapper removes its tables and routing rules. procd starts either backend again 5 s after it ends, as often as it takes.

### The proxy's page

Services → Proxy shows the proxy whichever backend runs it: whether it holds the traffic, the backend, the model's subscriptions with their nodes and when each was fetched, the nodes the backend leaves out, a link to the backend's own web UI under the API's address, and the last lines of the proxy's log. It starts, stops and restarts the backend, turns its start at boot on and off, fetches every subscription now (`orbyt-proxy update --all`, where the hourly update fetches those that are due), and switches the backend. It changes nothing of the model, which is the push's. `orbyt-proxy status` prints what it shows of the model, as JSON, without a subscription's address, a share link or the token. The engine's runs that fetch or switch, the page's, cron's and a push's, run one at a time, each waiting for the one before; while one runs, or the backend's service acts, the page shows the proxy busy and refuses what would run beside it.

## Pushing

Once per router, pin its SSH host key, over the LAN:

```sh
just config-trust 10.0.0.1
```

It writes the router's Ed25519 host key to `known_hosts` and prints its fingerprint. Compare that with the one the router shows itself, on its console or in the web terminal: `dropbearkey -y -f /etc/dropbear/dropbear_ed25519_host_key` ends with `Fingerprint: SHA256:…`. Only when they match, commit `known_hosts`. The key stays through upgrades; a router that is flashed anew, or whose key changed for any other reason, is refused until it is pinned again: find out why first.

```sh
just config-push 10.0.0.1 --identity ~/.ssh/orbyt
```

The push logs in as root with that key (or the agent's), never with a password, and only to the router whose host key `known_hosts` holds, whatever its address; neither the workstation's own known hosts nor its SSH settings count. Put the key's public half in the router's `/etc/dropbear/authorized_keys` first (LuCI: System, Administration, SSH-Keys). Then:

1. The secrets are decrypted into the system's temporary directory, never a work volume, which goes when the push ends, and the templates are filled in. Tailscale's login server must be an `https` URL, a share user's name a system user name (lowercase letters, digits, `_` and `-`) and each password one line, or the push stops here. Its files are root's alone, here and in the router's copy, `/var/run/orbyt-push` (root's alone to make, unlike `/tmp`), which goes too, however the push ends.
2. The router checks every service whose files changed since its last push before it changes anything: the proxy's model by the engine, which renders the selected backend's configuration from it, with the subscriptions as last fetched, and passes it to the backend's `/etc/init.d/<backend> check`, which checks it as the service would run it (`honk-core check` on the entry around it, `sing-box check` on the directory beside the firmware's part); each uci configuration's batches, in order, on a copy of the configuration that keeps their changes to itself; that no share user has the name of a system account, such as `network`; and that the data disk, which holds the Pods, is mounted. A batch that changes a package the router holds uncommitted changes to stops the push here, naming the package: those of the command line (`uci changes <package>`) and those a session of the web interface has yet to apply, which it would otherwise write over what was pushed. Commit, apply or revert them first. A push that fails here changes nothing.
3. The router then pushes these services in turn: the network first, as a new router's PPPoE account dials only now, then the proxy, the router's DNS and its route out, then the others in name order, which so reach the internet over the WAN and through the proxy from the start. Each has its files written and is reloaded: a uci configuration is committed package by package from the push's own changes, so that uncommitted changes to other packages stay uncommitted; the proxy's push fetches every subscription and renders the selected backend's configuration before the backend restarts, the other backend disabled and stopped; the Pods' pulls the images the router lacks while the Pods run on, and replaces only those whose declaration changed. After the network, the push waits up to a minute for the WAN to come up, and says so if it does not, failing nothing.
4. After each service, the router waits until it is back: its own check passes (the backend's health check, the LAN up, `tailscale status`, ksmbd serving the shares it offers, every Pod running), and every daemon that ran before runs on without a restart for as long as procd may take to act on the change: its longest trigger delay, then twice the longest stop timeout among those daemons, then one more check (13 s with the image's defaults). A reload still to come, a restart under way and a daemon procd keeps starting again all show within it. A daemon whose configuration the push switched off (`enabled`), or took a section of its own from, may stop. Before the first service, the router watches its daemons for 15 s: one that stops or restarts by itself meanwhile, as cloudflared does every few seconds while the WAN is down, is named, and no service is held to it.
5. A service that is back stays pushed once the workstation has read so over a new SSH connection, which shows that the router can still be reached; it opens one every two seconds. A push that the workstation can no longer follow, because a firewall rule shuts SSH out or an address is wrong, is thus undone by the router after a minute.

A service that does not come back, or that nobody read about, gets everything the push changed for it back: for a uci configuration the packages its batches change; for the proxy its model, the subscriptions as fetched, and each backend's configuration and start-at-boot switch; for Tailscale tailscaled's state, so it is logged in as before without logging in again; for the share users `/etc/passwd`, `/etc/group` and ksmbd's user database; for the Pods their declarations. It is reloaded with it, and the push fails, naming it. The push goes on with the next service after one that did not come back, and ends at one that nobody read about.

### A push without its workstation

The router carries the push out by itself, apart from any SSH session, and the workstation follows it. A connection that is lost, as while the network restarts, is tried again for twenty minutes. Ctrl-C before the router has begun to change anything ends the push there and removes it; after that the router goes on: it puts the service it is at back after a minute and ends. What it said and how it ended is in `/var/run/orbyt-push` until the next push (`log`, `state`), the files it was sent are not.

A push that a power cut or a restart of the router ends is undone at the next boot, before the services start: what the service it was at had stays in `/etc/orbyt-push`, for root alone, until the push of that service is over. Of the Pods, whose declarations are on the data disk, it is the next push that does so. The push itself then says that it is no longer on the router: push again.

While a push runs, another is refused, naming the address and the time the first came from.

A push that gives the router another LAN address is told where the router will be, and goes on there:

```sh
just config-push 10.0.0.1 --identity ~/.ssh/orbyt --new-host 10.0.7.1
```

The workstation must reach the new address within a minute of the network's restart, and it holds a lease of the old network, so give its interface an address of the new one beside the lease first (on macOS `sudo ifconfig en0 alias 10.0.7.2/24`, on Linux `sudo ip address add 10.0.7.2/24 dev eth0`), and renew the lease once the push is through. Without `--new-host`, or when the address is not reached, the router goes back to the old one. The next push names the new address alone.

### What leaves the repository

A share user or a Pod that is no longer in the repository is removed by the next push, the last one too: the user with its account and password, not its files; the Pod with its declaration, not the directories it mounts. Users and Pods made on the router by hand are left alone. A push that changes the Pods needs the data disk; on a router that lost it for good, `rm /etc/orbyt-config/pods` has the Pods taken for never pushed once they are out of the repository.

A uci template is a list of commands, so a line taken out of it changes nothing on the router: what is to go is deleted by a command. `delete` fails for what is already gone, and a push would stop at it the second time, so a section is set first, which makes it if it is not there:

```
set network.phone=wireguard_wg0
delete network.phone
```

A list is made anew the same way, with `del_list` before each `add_list`, or with its section, as the skeleton's `acme.uci.tmpl` does: `add_list` alone adds the value again at every push of its template. A section is named (`set network.phone=wireguard_wg0`), never added with `uci add`, which makes another at every push and stops this one.

### Tailscale, the share users and the web interface

Tailscale logs in with `tailscale up --force-reauth --auth-key=file:<the key's file in the router's copy>`: the key is in a file only root reads, never on a command line, and goes once the login succeeded. A node logged in already ignores a key without `--force-reauth`, so a new key would not take effect, nor a refused one be noticed; with it, the node logs in anew, which drops the tailnet's connections for a moment: push over the LAN, not over the tailnet.

The web interface shows what the push alone writes and leaves it alone: the Containers page opens each Pod's declaration read-only (`docs/services.md`). The settings the image's own pages offer, the health check's limits, the release sync's and einat's, are uci configurations like any other: a template of the repository that sets one wins at the next push. Tailscale's page logs in and out and changes the node's settings too. The push's login runs only when what it logs in with changed since the last push (`tailscale.auth_key`, `tailscale.login_server`), and sets the node's settings anew (`--reset`: the LAN advertised, as the router has it then, nothing else); until then what the page did stands, and a private repository without `tailscale.auth_key` leaves Tailscale to the page. After a push that moves the LAN, advertise the new prefix on that page, or push a new key.

Pushing the same configuration again reloads nothing. What the push wrote is kept through upgrades: the uci configuration, the proxy's model (`/etc/orbyt-proxy`), the subscriptions as last fetched (`/etc/orbyt-proxy-cache`) and whether each backend starts at boot (its `/etc/rc.d` links), the backend's selection (`/etc/config/orbyt-proxy`), `/etc/tailscale`, `/etc/orbyt-config` (the checksums of what was last pushed), the share users.

## The age key

The age key decrypts every secret, and nothing else does: lose it, and the repository is locked for good. `config-init` makes it, when there is none, in the key file, where sops looks for it: `$SOPS_AGE_KEY_FILE` if set, else `sops/age/keys.txt` in `$XDG_CONFIG_HOME` if set, else in `~/Library/Application Support` on macOS and in `~/.config` on Linux. On a Mac, a key in `~/.config/sops/age/keys.txt` is found only through one of the two variables. The key is a post-quantum one, ML-KEM-768 with X25519, whose recipient starts with `age1pq1`, so that a recording of the repository made now cannot be decrypted by a future quantum computer. Of a key file that holds several keys `config-init` takes the first post-quantum one, and it refuses a file that holds none. Ask age for one by name, `age-keygen -pq`: an age before 1.4, such as another one on the `PATH`, makes an X25519 key unless told (`type -a age-keygen` shows which one runs).

- **Back it up offline** as soon as it exists: the file on a medium kept away from the workstation, or its one `AGE-SECRET-KEY-PQ-1...` line printed on paper or in a password manager.
- **Restore** it by writing that line back into the key file (mode 600). `age-keygen -y <key file>` prints its recipient, which must be the one in `.sops.yaml`.
- **Replace** it: make a new key into a file beside the key file (`age-keygen -pq -o <directory>/new.txt`) and append its lines to the key file, keeping the old key's there for now; put its recipient in `.sops.yaml` in place of the old one; for each encrypted file run `sops updatekeys -y <file>`, then `sops rotate -i <file>`, which encrypts the file anew under a new data key; check that no file names the old recipient any more (`grep -l <old recipient> <files>` prints nothing) and that each decrypts (`sops decrypt <file>`), commit, back the new key up, and only then take the old key's lines out of the key file. Keep the old key's backup: the repository's history stays encrypted to it. When the old key was lost to someone else, the secrets themselves are safe only once each is replaced.
- **A second recipient** keeps the repository open should the workstation's key be lost with its backup: make a key on an offline medium (`age-keygen -pq -o`), add its recipient to `.sops.yaml` beside the first (`age: <first>,<second>`), run `sops updatekeys` on every encrypted file, and commit. Either key then decrypts everything.
