# Operating the router

The router's own configuration and secrets live in a private repository of their own, encrypted, and reach the router with `config-push` (r4s-release-pipeline D6). The image carries none of them, so a new slot gets them from the upgrade's backup and a new router gets them from a push.

## A new router

1. Write the factory image to the board's boot disk ([migration-single-to-ab.md](migration-single-to-ab.md), step 2) and boot it. It answers at 10.0.0.1, `orbyt.internal` by name, and hands the LAN 10.0.0.100 to 10.0.0.249, each host named `<host>.internal` by the name it gives with its lease; the WAN has no PPPoE account until the push brings one.
2. From a computer on a LAN port, open `http://10.0.0.1`. root has no password yet: set one under System → Administration → Router Password, and add the public half of the key the push logs in with under SSH-Keys on the same page. Once the push is through, SSH takes that key alone (`uci/dropbear.uci.tmpl`).
3. Plug in the USB SSD and set it up as the data disk under Services → Data disk, or with `orbyt-data init` ([services.md](services.md)).
4. Make the private repository (below) and put the router's own settings in it: the PPPoE account and the other secrets, the upload rate in `uci/qosify.uci.tmpl`, honk's nodes in `honk/config.dae.enc`.
5. Pin the router's host key (Pushing, below), then push. The WAN dials, and honk starts, now and at every boot.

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
| `honk/*.dae.enc` | honk's configuration, encrypted, since its nodes, subscriptions and native API token are secrets: `config.dae.enc`, and any file it includes. It starts as the image's template (below). Never `lan_interface`, `wan_interface` or `data_dir`: the firmware sets them, and its values win. The native API only in token mode, and never writing the configuration (below) |
| `uci/<config>.uci.tmpl` | uci batches; `@path@` is the secret at that path, e.g. `set network.wan.password='@pppoe.password@'`. `network.uci.tmpl` holds the PPPoE account and WireGuard's key, `ddns.uci.tmpl` the two dynamic DNS services, off until their records are named, `acme.uci.tmpl` the router's certificate, off until it is named, `cloudflared.uci.tmpl` the connector to a Cloudflare Tunnel, off until the tunnel is made (`docs/services.md`), `dropbear.uci.tmpl` SSH by key alone, `qosify.uci.tmpl` the upload rate cake shapes the WAN to, qosify's 100mbit until it is set to about 90 % of the line's measured upload, `system.uci.tmpl` the time zone, Asia/Taipei, which the log's times and the daily jobs follow (without it the router keeps UTC) |
| `pods/*.yaml.enc` | Pod declarations, encrypted, as a Pod's environment often holds a secret; a `<pod>.options` beside one where it needs them. A plain `pods/*.yaml` stops the push |

Edit an encrypted file with sops, which decrypts it into a temporary file for the editor and encrypts it again, and commit as usual:

```sh
sops ~/Projects/orbyt-config/secrets/secrets.enc.yaml
sops ~/Projects/orbyt-config/honk/config.dae.enc
sops ~/Projects/orbyt-config/pods/torrent.yaml.enc
```

A new Pod is encrypted from a file outside the repository, as a whole file, as honk's are:

```sh
cd ~/Projects/orbyt-config
sops encrypt --filename-override pods/torrent.yaml.enc ~/torrent.yaml >pods/torrent.yaml.enc
```

Nothing goes in as plain text: the `.gitignore` admits only the paths above, and gitleaks finds nothing in the history (`gitleaks git ~/Projects/orbyt-config`). A repository made before release-chain-hardening takes the skeleton's `.gitignore` (`scripts/config-init.d/gitignore`).

### honk's template

The image's `/etc/honk/config.dae` and the private repository's first `honk/config.dae.enc` are one file, `feed/net/honk/files/config.dae`, which `honk check` takes as it is. Without a node it sends everything direct, in the kernel, as the router does without honk. It holds the parts a configuration needs on this router:

- `bootstrap_resolver`, a resolver honk reaches direct for its nodes' names: the router's own resolver is dnsmasq, which asks honk first.
- A `dns` section with a resolver of the mainland, `alidns`, always direct, where honk's built-in default would be the same server left implicit.
- `dip(geoip: private) -> direct(must)` as the first rule: the LAN, the containers, WireGuard, the tailnet and every other private address stay direct whatever the rules after it say.
- `dial_mode: domain++` (honk's default is `domain`): a connection honk takes in is routed again by the domain sniffed from it (TLS SNI or HTTP Host), unchecked against what the domain resolves to, and a node dials the domain. Domain rules then hold for a client that resolved the name elsewhere, through DNS over HTTPS for one, and a node resolves the name where it is. A rule's `direct(must)`, and what the kernel keeps direct, is never sniffed. `check_interval`, how often each node's health is checked, at honk's default.
- An empty `node` section and a group `proxy` of every node, which drops a new connection while no node answers (`final: direct` sends it direct instead).

The lines under "With nodes", commented, split traffic for the mainland: the mainland's addresses and names direct, the rest through the nodes, and the names the mainland's resolvers answer falsely asked through them. Declare the nodes (or a subscription) and uncomment those lines in place of the two `fallback` lines they name. `geoip: cn` and `geosite: cn` are honk's geodata, which the image does not ship and honk fetches only while its native API is on (below): its daily update is the native API's. Until honk has fetched it (`docs/services.md`), and for good with the native API off, those rules match nothing and the mainland's traffic goes through the nodes too.

### What honk's rules route

honk's rules route the router's own traffic as they route the LAN's (honk-router-traffic): honk holds the interface of the default route, `pppoe-wan`, and a connection the router opens to a target the rules send through the proxy leaves through it, `orbyt-sync`'s downloads, apk, the DDNS updater and ACME's client among them. Its own connections, to its nodes and DNS upstreams, never come back to it. The firmware's rules come before the configuration's, and send direct whatever it says what keeps the router online and reachable while the proxy is not:

| Direct | Why |
|---|---|
| `udhcpc`, `odhcp6c`, `ntpd` | its addresses and its clock, which TLS to the nodes needs |
| `dnsmasq` | its queries to the WAN's resolvers, which it asks after honk: the router's DNS while honk's does not answer |
| `tailscaled`, `cloudflared` | remote access to the router that does not depend on the proxy |
| WireGuard's own packets | WireGuard is the kernel's, with no process to name: `wg0` marks its packets with honk's bypass mark (`option fwmark '0x100'`, `HONK_BYPASS_MARK` in `/lib/functions/honk.sh`), as honk marks its own connections, and honk lets them leave as they are. A LAN host's packets from the same port go by the rules. Another WireGuard interface goes direct with the same option |

A configuration whose rules send everything through a node that is down cuts the router off from all but these, as it does the LAN; stopping honk sends everything direct. Connections that come in from the WAN to the router are answered direct.

### honk's native API

honk's native API (and doona, its web UI) is off unless the configuration turns it on, and the push takes it only with a static token: `password_auth` lets the first visitor create the administrator, `allow_anonymous_loopback` needs no credential at all, and `config_write` would let the API change a configuration whose canonical copy is this repository. A push that sets any of them, in any spelling honk reads as true (`true`, `yes`, `1`, `on`, in any case), or that sets a blank `secret`, fails before the router changes. On the router the firmware's settings, which honk takes last, turn the three off whatever the configuration says, so an edit in LuCI's editor cannot turn them on either. honk listens where `listen` says; fw4 rejects input from `wan`, `podman`, `wg` and `tailscale`, so only the LAN reaches it. A configuration with rules on geoip or geosite codes needs it on, with `ui` or without: honk fetches and updates its geodata only from the native API.

```dae
experimental {
    native_api {
        enabled: true
        listen: '0.0.0.0:9527'
        secret: '<a long random token>'
        ui: 'embedded'
    }
}
```

### honk's reading of dae's syntax

honk reads dae's syntax, but not all of it alike (as the version `feed/net/honk` builds reads it):

- `pname()` matches its name anywhere in the process name, where dae matched the whole name; both are cut to 15 bytes.
- `t`, `y`, `f` and `n` read as false, with a warning; `nfqueue_enable`, `shutdown_wait_connections` and the syslog flags refuse them.
- `so_mark_from_dae` reads as hex, with or without `0x`; the mark of `direct(mark: 010)` is decimal, and hex only with `0x`.
- One `key: value` per line. `#` starts the only comment there is, and a `#` glued to a bare value is part of the value, with a warning; a line that starts with `/*` is dropped with a warning, and the lines after it are read as they are.
- A node scheme other than ss, vmess (TCP), vless, trojan, anytls, hysteria and hysteria2, tuic, juicity and socks rejects the whole configuration (a subscription skips such a node); of a chain `a -> b`, only `a` is read.
- Group policies `random` and `min` become a selector, with a warning; `fixed(N)` loses its index; a group and a node cannot share a name.
- A subscription is http:// or https://, and a `file://` one rejects the configuration; subscriptions refresh daily by default.
- `global` keys honk takes and ignores: `allow_insecure`, `sniffing_timeout`, `tls_fragment*`, `mptcp`, `fallback_resolver`, `bandwidth_max_*`, `auto_config_kernel_parameter`, `tproxy_port_protect`, `pprof_port`, `disable_waiting_network`; `utls_imitate` keeps the Chrome profile and warns of any other. A key honk does not know is skipped with a warning.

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
2. Everything is checked on the router before anything changes: honk's configuration with `/etc/init.d/honk check`, which runs `honk-core check` on the entry the honk service would run around it, and each service's uci batches, in order, on a copy of the configuration that keeps their changes to itself. A batch that changes a package the router holds uncommitted changes to, as LuCI holds them until Save & Apply, stops the push here, naming the package: commit or revert them first (`uci changes <package>`). A push that fails here changes nothing.
3. Each service whose files changed since its last push (honk, network and the other uci configurations, tailscale, smb, pods) is written and reloaded in turn (a uci configuration committed package by package from the push's own changes, so that uncommitted changes to other packages stay uncommitted): the network first, as a new router's PPPoE account dials only now, then honk, the router's DNS and its route out, then the others in name order, which so reach the internet over the WAN and through honk from the start. After the network, the push waits up to a minute for the WAN to come up, and says so if it does not, failing nothing. After each service, the push waits until it is back: its own check passes (honk's health check, the LAN up, `tailscale status`, ksmbd serving the shares it offers, every Pod running), and every daemon that ran before runs on without a restart for as long as procd may take to act on the change: its longest trigger delay, then twice the longest stop timeout among those daemons, then one more check (13 s with the image's defaults). A reload still to come, a restart under way and a daemon procd keeps starting again all show within it. One that does not come back gets everything the push changed for it back (for Tailscale its key and tailscaled's state, so it is logged in as before without logging in again; for the SMB users `/etc/passwd`, `/etc/group` and ksmbd's user database), is reloaded with it, and the push fails, naming it. Before the first service, the router watches its daemons for 15 s: one that stops or restarts by itself meanwhile, as cloudflared does every few seconds while the WAN is down, is named, and no service is held to it.

Tailscale logs in with `tailscale up --force-reauth --auth-key=file:/etc/orbyt-config/tailscale.key`: the key is in a file only root reads, never on a command line, and the file goes once the login succeeded. A share user is an account of its own: a name that is already a system account, such as `network`, fails the push and leaves that account alone. A node logged in already ignores a key without `--force-reauth`, so a new key would not take effect, nor a refused one be noticed; with it, the node logs in anew, which drops the tailnet's connections for a moment: push over the LAN, not over the tailnet.

The web interface shows what the push alone writes and leaves it alone: the Containers page opens each Pod's declaration read-only (`docs/services.md`). The settings the image's own pages offer, the health check's limits, the release sync's and einat's, are uci configurations like any other: a template of the repository that sets one wins at the next push. Tailscale's page logs in and out and changes the node's settings too. The push's login runs only when what it logs in with changed since the last push (`tailscale.auth_key`, `tailscale.login_server`, the LAN's prefix), and sets the node's settings anew (`--reset`: the LAN advertised, nothing else); until then what the page did stands, and a private repository without `tailscale.auth_key` leaves Tailscale to the page.

Pushing the same configuration again reloads nothing. What the push wrote is kept through upgrades: the uci configuration, `/etc/honk` and whether honk starts at boot (its `/etc/rc.d` links), `/etc/tailscale`, `/etc/orbyt-config` (what was last pushed), the SMB users.

## The age key

The age key decrypts every secret, and nothing else does: lose it, and the repository is locked for good. `config-init` makes it, when there is none, in the key file, where sops looks for it: `$SOPS_AGE_KEY_FILE` if set, else `sops/age/keys.txt` in `$XDG_CONFIG_HOME` if set, else in `~/Library/Application Support` on macOS and in `~/.config` on Linux. On a Mac, a key in `~/.config/sops/age/keys.txt` is found only through one of the two variables. `config-init` makes a post-quantum key, ML-KEM-768 with X25519, whose recipient starts with `age1pq1`; an X25519 key's starts with `age1` alone. Of a key file that holds several keys it takes the first post-quantum one; of one that holds none, its first key, and it says that the secrets are encrypted to X25519 alone. Ask age for one by name, `age-keygen -pq`: age 1.4, the flake's since nixos-26.11, makes one by default, but age 1.3, the flake's before, and any other age on the `PATH` make an X25519 key unless told (`age --version` shows which one runs, `type -a age-keygen` where it comes from).

- **Back it up offline** as soon as it exists: the file on a medium kept away from the workstation, or its one `AGE-SECRET-KEY-PQ-1...` line (`AGE-SECRET-KEY-1...` for an X25519 key) printed on paper or in a password manager.
- **Restore** it by writing that line back into the key file (mode 600). `age-keygen -y <key file>` prints its recipient, which must be the one in `.sops.yaml`.
- **Replace** it: make a new key with `age-keygen -pq -o`, put its recipient in `.sops.yaml`, re-encrypt each file with `sops updatekeys <file>` while the old key is still in the key file, commit, and back the new key up.
- **Move to a post-quantum key**, so that a recording of the repository made now cannot be decrypted by a future quantum computer: make one into a file beside the key file (`age-keygen -pq -o <directory>/pq.txt`), check that its recipient (`age-keygen -y <directory>/pq.txt`) starts with `age1pq1`, and append its lines to the key file, keeping the old key's there for now; put its recipient in `.sops.yaml` in place of the old one; for each encrypted file run `sops updatekeys -y <file>`, then `sops rotate -i <file>`, which encrypts the file anew under a new data key; check that no file names the old recipient any more (`grep -l <old recipient> <files>` prints nothing) and that each decrypts (`sops decrypt <file>`), which only the new key can now, commit, back the new key up, and only then take the old key's lines out of the key file. Keep the old key's backup: the repository's history stays encrypted to it, and with it to X25519 alone. A secret that matters beyond that, such as a node's credentials, is safe only once it is replaced.
- **A second recipient** keeps the repository open should the workstation's key be lost with its backup: make a key on an offline medium (`age-keygen -pq -o`), add its recipient to `.sops.yaml` beside the first (`age: <first>,<second>`), run `sops updatekeys` on every encrypted file, and commit. Either key then decrypts everything.
