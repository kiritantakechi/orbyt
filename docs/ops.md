# Operating the router

The router's own configuration and secrets live in a private repository of their own, encrypted, and reach the router with `config-push` (r4s-release-pipeline D6). The image carries none of them, so a new slot gets them from the upgrade's backup and a new router gets them from a push.

## A new router

1. Write the factory image to the board's boot disk ([migration-single-to-ab.md](migration-single-to-ab.md), step 2) and boot it. It answers at 10.0.0.1, `orbyt.internal` by name, and hands the LAN 10.0.0.100 to 10.0.0.249, each host named `<host>.internal` by the name it gives with its lease; the WAN has no PPPoE account until the push brings one.
2. From a computer on a LAN port, open `http://10.0.0.1`. root has no password yet: set one under System → Administration → Router Password, and add the public half of the key the push logs in with under SSH-Keys on the same page. Once the push is through, SSH takes that key alone (`uci/dropbear.uci.tmpl`).
3. Plug in the USB SSD and set it up as the data disk under Services → Data disk, or with `orbyt-data init` ([services.md](services.md)).
4. Make the private repository (below) and put the router's own settings in it: the PPPoE account and the other secrets, the upload rate in `uci/qosify.uci.tmpl`, the proxy's subscriptions and nodes in `proxy/proxy.toml.enc`.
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
| `proxy/*.toml.enc` | the proxy's model, encrypted, since its subscriptions, nodes and API token are secrets: every file, read in name order and merged into one model, so that the rules can live apart from the secrets (`config.toml.enc` and `secrets.toml.enc`, say). It starts as the image's template, `proxy.toml.enc` (below). It has no key for what the firmware sets: a key it does not know stops the push, naming its file and line. A plain `proxy/*.toml` stops the push too |
| `uci/<config>.uci.tmpl` | uci batches; `@path@` is the secret at that path, e.g. `set network.wan.password='@pppoe.password@'`. `network.uci.tmpl` holds the PPPoE account and WireGuard's key, `ddns.uci.tmpl` the two dynamic DNS services, off until their records are named, `acme.uci.tmpl` the router's certificate, off until it is named, `cloudflared.uci.tmpl` the connector to a Cloudflare Tunnel, off until the tunnel is made (`docs/services.md`), `dropbear.uci.tmpl` SSH by key alone, `qosify.uci.tmpl` the upload rate cake shapes the WAN to, qosify's 100mbit until it is set to about 90 % of the line's measured upload, `system.uci.tmpl` the time zone, Asia/Taipei, which the log's times and the daily jobs follow (without it the router keeps UTC) |
| `pods/*.yaml.enc` | Pod declarations, encrypted, as a Pod's environment often holds a secret; a `<pod>.options` beside one where it needs them. A plain `pods/*.yaml` stops the push |

Edit an encrypted file with sops, which decrypts it into a temporary file for the editor and encrypts it again, and commit as usual:

```sh
sops ~/Projects/orbyt-config/secrets/secrets.enc.yaml
sops ~/Projects/orbyt-config/proxy/proxy.toml.enc
sops ~/Projects/orbyt-config/pods/torrent.yaml.enc
```

A new Pod is encrypted from a file outside the repository, as a whole file, as the proxy's model is:

```sh
cd ~/Projects/orbyt-config
sops encrypt --filename-override pods/torrent.yaml.enc ~/torrent.yaml >pods/torrent.yaml.enc
```

Nothing goes in as plain text: the `.gitignore` admits only the paths above, and gitleaks finds nothing in the history (`gitleaks git ~/Projects/orbyt-config`). A repository made before release-chain-hardening takes the skeleton's `.gitignore` (`scripts/config-init.d/gitignore`).

### The proxy's model

The proxy is described once, for every backend it may run on, in TOML: `orbyt-proxy`, the proxy's engine, renders honk's configuration from it whenever honk starts or reloads, and every hour after fetching the subscriptions that are due (proxy-engine). On the router the model is `/etc/orbyt-proxy/*.toml`, the push's copy; honk's `/etc/honk/config.dae` is what the engine rendered, rewritten at the next start: edit the model, never that file. `orbyt-proxy check` checks the model on the router without changing anything, and `orbyt-proxy render` writes honk's configuration once honk's own check passes it. The files of a model are merged: tables key by key, lists one after the other, and a value set in two files is refused, naming the second.

| Table | Keys |
|---|---|
| `[general]` | `log_level` (error, warn, info, debug, trace; info), `check_url` (the URL each node's health check asks), `check_interval` (`30s`, `10m`, `1h`), `bootstrap_resolver` (an address, port 53 unless named: where the engine resolves the subscriptions' hosts and honk its nodes' names, direct) |
| `[[subscription]]` | `name`, `url` (http or https), `interval` (how often it is fetched: `24h` unless set, `1m` at least), `user_agent` (for a provider that answers by client) |
| `[[node]]` | `link`, a share link (ss, vmess, vless, trojan, anytls, hysteria2 or hy2, hysteria, tuic, juicity, socks5, socks4), and `name`, which the link's fragment gives otherwise |
| `[[group]]` | `name`; `policy`, `urltest` (the node of the lowest latency, within `tolerance` ms of the one chosen) or `selector` (the `default`, until someone picks another), `selector` unless set; `nodes`, filters of nodes; `members`, other groups, `direct` and `block`, after the nodes; `default`; `fallback`, the group, `direct` or `block` that takes the traffic while the group has nothing to choose |
| `[route]` | `final`, where what no rule takes goes (`direct` unless set), and `[[route.rule]]`s, in order |
| `[dns]` | `prefer` (`ipv4` or `ipv6`), `final` (the server of a name no rule takes; the first server unless set), `[[dns.server]]`s (`name`, `address` as `udp://`, `tcp://`, `tcp+udp://`, `tls://`, `https://`, `h3://` or `quic://`, `via`, the group a server is asked through, `direct` unless set) and `[[dns.rule]]`s (names as a route rule's, `type`, the query types, and `to`, a server or `reject`) |
| `[api]` | the backend's API, off without it: `listen`, `secret` (16 characters at least, the token every request needs), `ui` (true serves honk's web UI, doona), `allowed_hosts` |
| `[geodata]` | `via`, the group the backend fetches `geoip` and `geosite` data through (`direct` unless set) |

A filter of `nodes` takes the nodes `from` the subscriptions it names and `own` (the `[[node]]`s), all of them unless set, whose name matches the regular expression `name` and not `exclude`; a node a group's filters take more than once counts once. The engine selects them itself, and names each in honk's configuration: nodes are named as their links name them, a name taken already gets ` 2`, ` 3` after it, and a node whose link is another's is dropped.

A rule's keys are `domain` (the name), `domain_suffix` (the name and every name below it), `domain_keyword`, `domain_regex`, `geosite`, `ip` (addresses and prefixes), `geoip`, `port` (numbers and ranges, `"8000-8999"`), `source_ip`, `source_port`, `network` (`tcp` or `udp`), `process` (the router's own processes by name), and `unless`, a table of the same keys. A rule matches when each of its keys matches, a key when any of its values does, and not when anything in `unless` does; `to` is a group, `direct` or `block`. A rule decided by addresses, ports and processes alone that sends direct keeps the connection in the kernel, unsniffed, as long as no rule before it needs a name.

The image's `/etc/orbyt-proxy/proxy.toml` and the private repository's first `proxy/proxy.toml.enc` are one file, `feed/utils/orbyt-daemons/files/orbyt-proxy/etc/orbyt-proxy/proxy.toml`. Without a node it sends everything direct, in the kernel, as the router does without the proxy. It holds what a model needs on this router: `bootstrap_resolver`, since the router's own resolver, dnsmasq, asks the proxy first; a resolver of the mainland, `alidns`, always direct; the private addresses (the LAN, the containers, WireGuard, the tailnet) direct as the first rule; and a group `proxy` of every node, which drops a new connection while no node answers (`fallback = "direct"` sends it direct instead). The lines under "With nodes", commented, split traffic for the mainland. `geoip` and `geosite` are honk's geodata, which the image does not ship and honk fetches only while its API is on (below); until honk has fetched it, those rules match nothing.

A subscription is fetched direct, whatever the rules say: the engine resolves its host itself, at `bootstrap_resolver` or the WAN's resolvers, and its connections carry honk's bypass mark. It keeps each subscription's last good list of links in `/etc/orbyt-proxy-cache`: a fetch that fails, or whose answer lists no share link (the format of another client: set a `user_agent` the provider answers with links), keeps it, and cron tries again within the hour. A push fetches every subscription anew. A node honk cannot dial is left out, and named in the log (`logread -e orbyt-proxy`).

### What the proxy's rules route

The model's rules route the router's own traffic as they route the LAN's (honk-router-traffic): honk holds the interface of the default route, `pppoe-wan`, and a connection the router opens to a target the rules send through the proxy leaves through it, `orbyt-sync`'s downloads, apk, the DDNS updater and ACME's client among them. Its own connections, to its nodes and DNS upstreams, never come back to it. The firmware's rules come before the model's, and send direct whatever it says what keeps the router online and reachable while the proxy is not:

| Direct | Why |
|---|---|
| `udhcpc`, `odhcp6c`, `ntpd` | its addresses and its clock, which TLS to the nodes needs |
| `dnsmasq` | its queries to the WAN's resolvers, which it asks after honk: the router's DNS while honk's does not answer |
| `tailscaled`, `cloudflared` | remote access to the router that does not depend on the proxy |
| WireGuard's own packets | WireGuard is the kernel's, with no process to name: `wg0` marks its packets with honk's bypass mark (`option fwmark '0x100'`, `HONK_BYPASS_MARK` in `/lib/functions/honk.sh`), as honk marks its own connections, and honk lets them leave as they are. A LAN host's packets from the same port go by the rules. Another WireGuard interface goes direct with the same option |

A model whose rules send everything through a node that is down cuts the router off from all but these, as it does the LAN; stopping honk sends everything direct. Connections that come in from the WAN to the router are answered direct.

### The proxy's API

honk's native API (and doona, its web UI) is off unless the model has an `[api]`, and the model has it only with a static token: it has no key for password login, which lets the first visitor create the administrator, for loopback access without a credential, or for writes to a configuration whose canonical copy is this repository. On the router the firmware's settings, which honk takes last, turn the three off whatever honk's configuration says. honk listens where `listen` says; fw4 rejects input from `wan`, `podman`, `wg` and `tailscale`, so only the LAN reaches it. A model with rules on geoip or geosite codes needs it on, with `ui` or without: honk fetches and updates its geodata only from the native API. A change of the API's settings takes effect when honk restarts, which a push does.

```toml
[api]
listen = "0.0.0.0:9527"
secret = "<a long random token>"
ui = true
```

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
2. Everything is checked on the router before anything changes: the proxy's model by the engine, which renders honk's configuration from it, with the subscriptions as last fetched, and passes it to `/etc/init.d/honk check`, which runs `honk-core check` on the entry the honk service would run around it, and each service's uci batches, in order, on a copy of the configuration that keeps their changes to itself. A batch that changes a package the router holds uncommitted changes to, as LuCI holds them until Save & Apply, stops the push here, naming the package: commit or revert them first (`uci changes <package>`). A push that fails here changes nothing.
3. Each service whose files changed since its last push (proxy, network and the other uci configurations, tailscale, smb, pods) is written and reloaded in turn (a uci configuration committed package by package from the push's own changes, so that uncommitted changes to other packages stay uncommitted): the network first, as a new router's PPPoE account dials only now, then the proxy, the router's DNS and its route out, whose push fetches every subscription and renders honk's configuration before honk restarts, then the others in name order, which so reach the internet over the WAN and through the proxy from the start. After the network, the push waits up to a minute for the WAN to come up, and says so if it does not, failing nothing. After each service, the push waits until it is back: its own check passes (honk's health check, the LAN up, `tailscale status`, ksmbd serving the shares it offers, every Pod running), and every daemon that ran before runs on without a restart for as long as procd may take to act on the change: its longest trigger delay, then twice the longest stop timeout among those daemons, then one more check (13 s with the image's defaults). A reload still to come, a restart under way and a daemon procd keeps starting again all show within it. One that does not come back gets everything the push changed for it back (for the proxy its model, the subscriptions as fetched and honk's configuration; for Tailscale its key and tailscaled's state, so it is logged in as before without logging in again; for the SMB users `/etc/passwd`, `/etc/group` and ksmbd's user database), is reloaded with it, and the push fails, naming it. Before the first service, the router watches its daemons for 15 s: one that stops or restarts by itself meanwhile, as cloudflared does every few seconds while the WAN is down, is named, and no service is held to it.

Tailscale logs in with `tailscale up --force-reauth --auth-key=file:/etc/orbyt-config/tailscale.key`: the key is in a file only root reads, never on a command line, and the file goes once the login succeeded. A share user is an account of its own: a name that is already a system account, such as `network`, fails the push and leaves that account alone. A node logged in already ignores a key without `--force-reauth`, so a new key would not take effect, nor a refused one be noticed; with it, the node logs in anew, which drops the tailnet's connections for a moment: push over the LAN, not over the tailnet.

The web interface shows what the push alone writes and leaves it alone: the Containers page opens each Pod's declaration read-only (`docs/services.md`). The settings the image's own pages offer, the health check's limits, the release sync's and einat's, are uci configurations like any other: a template of the repository that sets one wins at the next push. Tailscale's page logs in and out and changes the node's settings too. The push's login runs only when what it logs in with changed since the last push (`tailscale.auth_key`, `tailscale.login_server`, the LAN's prefix), and sets the node's settings anew (`--reset`: the LAN advertised, nothing else); until then what the page did stands, and a private repository without `tailscale.auth_key` leaves Tailscale to the page.

Pushing the same configuration again reloads nothing. What the push wrote is kept through upgrades: the uci configuration, the proxy's model (`/etc/orbyt-proxy`), the subscriptions as last fetched (`/etc/orbyt-proxy-cache`) and whether honk starts at boot (its `/etc/rc.d` links), `/etc/tailscale`, `/etc/orbyt-config` (what was last pushed), the SMB users.

## The age key

The age key decrypts every secret, and nothing else does: lose it, and the repository is locked for good. `config-init` makes it, when there is none, in the key file, where sops looks for it: `$SOPS_AGE_KEY_FILE` if set, else `sops/age/keys.txt` in `$XDG_CONFIG_HOME` if set, else in `~/Library/Application Support` on macOS and in `~/.config` on Linux. On a Mac, a key in `~/.config/sops/age/keys.txt` is found only through one of the two variables. `config-init` makes a post-quantum key, ML-KEM-768 with X25519, whose recipient starts with `age1pq1`; an X25519 key's starts with `age1` alone. Of a key file that holds several keys it takes the first post-quantum one; of one that holds none, its first key, and it says that the secrets are encrypted to X25519 alone. Ask age for one by name, `age-keygen -pq`: age 1.4, the flake's since nixos-26.11, makes one by default, but age 1.3, the flake's before, and any other age on the `PATH` make an X25519 key unless told (`age --version` shows which one runs, `type -a age-keygen` where it comes from).

- **Back it up offline** as soon as it exists: the file on a medium kept away from the workstation, or its one `AGE-SECRET-KEY-PQ-1...` line (`AGE-SECRET-KEY-1...` for an X25519 key) printed on paper or in a password manager.
- **Restore** it by writing that line back into the key file (mode 600). `age-keygen -y <key file>` prints its recipient, which must be the one in `.sops.yaml`.
- **Replace** it: make a new key with `age-keygen -pq -o`, put its recipient in `.sops.yaml`, re-encrypt each file with `sops updatekeys <file>` while the old key is still in the key file, commit, and back the new key up.
- **Move to a post-quantum key**, so that a recording of the repository made now cannot be decrypted by a future quantum computer: make one into a file beside the key file (`age-keygen -pq -o <directory>/pq.txt`), check that its recipient (`age-keygen -y <directory>/pq.txt`) starts with `age1pq1`, and append its lines to the key file, keeping the old key's there for now; put its recipient in `.sops.yaml` in place of the old one; for each encrypted file run `sops updatekeys -y <file>`, then `sops rotate -i <file>`, which encrypts the file anew under a new data key; check that no file names the old recipient any more (`grep -l <old recipient> <files>` prints nothing) and that each decrypts (`sops decrypt <file>`), which only the new key can now, commit, back the new key up, and only then take the old key's lines out of the key file. Keep the old key's backup: the repository's history stays encrypted to it, and with it to X25519 alone. A secret that matters beyond that, such as a node's credentials, is safe only once it is replaced.
- **A second recipient** keeps the repository open should the workstation's key be lost with its backup: make a key on an offline medium (`age-keygen -pq -o`), add its recipient to `.sops.yaml` beside the first (`age: <first>,<second>`), run `sops updatekeys` on every encrypted file, and commit. Either key then decrypts everything.
