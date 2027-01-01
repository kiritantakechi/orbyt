# Operating the router

Site-specific router configuration and secrets live in a separate, encrypted Git repository and are deployed atomically via `just config-push`. Firmware images contain zero credentials: upgraded slots inherit configuration from the upgrade backup, and freshly flashed routers receive configuration from a push.

## Provisioning a new router

1. Flash the verified factory image to the board's boot disk ([install.md](install.md)) and power on. The router listens at `10.0.0.1` (`orbyt.internal`) and assigns DHCP leases from `10.0.0.100` to `10.0.0.249`, registering each client hostname under `.internal`. WAN PPPoE stays idle until credentials are pushed.
2. From a LAN workstation, open `http://10.0.0.1`. Set a `root` password under **System → Administration → Router Password**, and add your workstation's SSH public key under **SSH-Keys** on the same page. Once `config-push` runs, `uci/dropbear.uci.tmpl` disables SSH password authentication in favor of public-key login.
3. Attach the external USB SSD and initialize or adopt it under **Services → Data disk** or via `orbyt-data init` ([services.md](services.md)).
4. Initialize your private configuration repository (see below) and populate your credentials, WAN upload shaping rate (`uci/qosify.uci.tmpl`), and proxy subscriptions or nodes (`proxy/nodes.toml.enc`).
5. Pin the router's SSH host key (`just config-trust`) and run `just config-push`. WAN PPPoE connects and the configured services start immediately and on subsequent boots.

Back up the `age` private key offline immediately after `just config-init` creates it.

## Private configuration repository

`just config-init` initializes a standalone Git repository outside this codebase from the template in `scripts/config-init.d`:

```sh
just config-init ~/Projects/orbyt-config
export ORBYT_CONFIG_DIR="$HOME/Projects/orbyt-config"
```

Using `$HOME` rather than `~` inside quotes works identically in POSIX shells and `fish` (persist in `fish` with `set -Ux ORBYT_CONFIG_DIR ~/Projects/orbyt-config`).

| Path | Contents |
|---|---|
| `.gitignore` | Deny-by-default ignore list admitting only the tracked paths below so plaintext exports or editor backups can never be committed |
| `.sops.yaml` | Post-quantum `age` recipient key used to encrypt all secret files |
| `known_hosts` | Pinned Ed25519 SSH host key for the router (`just config-trust`) |
| `secrets/secrets.enc.yaml` | SOPS-encrypted credentials: `pppoe.username`, `pppoe.password`, `wireguard.private_key`, `tailscale.auth_key`, `tailscale.login_server`, `smb.users` (`name` and `password` entries), `cloudflare.api_token`, and `cloudflare.tunnel_token` |
| `proxy/*.toml.enc` | SOPS-encrypted TOML proxy model fragments (`nodes.toml.enc`, `groups.toml.enc`, `route.toml.enc`, `dns.toml.enc`, or custom splits). Unrecognized keys or unencrypted `proxy/*.toml` files abort the push |
| `uci/<config>.uci.tmpl` | UCI batch templates substituting `@path@` placeholders from `secrets.enc.yaml` (for example, `set network.wan.password='@pppoe.password@'`). Includes `network.uci.tmpl` (PPPoE and WireGuard), `ddns.uci.tmpl`, `acme.uci.tmpl`, `cloudflared.uci.tmpl`, `derper.uci.tmpl` ([services.md](services.md)), `dropbear.uci.tmpl` (key-only SSH), `qosify.uci.tmpl` (set upload bandwidth to roughly 90% of measured line speed), and `system.uci.tmpl` (timezone, `Asia/Taipei` in the template; UTC if unset) |
| `pods/*.yaml.enc` | SOPS-encrypted Kubernetes Pod manifests for Podman, plus optional `<pod>.options` flags alongside them. Unencrypted `pods/*.yaml` files abort the push |

Edit encrypted files in place with `sops`, which decrypts to a temporary file for `$EDITOR` and re-encrypts on save:

```sh
sops ~/Projects/orbyt-config/secrets/secrets.enc.yaml
sops ~/Projects/orbyt-config/proxy/nodes.toml.enc
sops ~/Projects/orbyt-config/pods/torrent.yaml.enc
```

Encrypt a new whole-file Pod manifest or proxy model fragment from outside the repository:

```sh
cd ~/Projects/orbyt-config
sops encrypt --filename-override pods/torrent.yaml.enc ~/torrent.yaml >pods/torrent.yaml.enc
```

Verify at any time that git history contains zero plaintext secrets with `gitleaks git ~/Projects/orbyt-config`.

### Unified proxy model

`orbyt-proxy` compiles a single backend-neutral TOML model into the active proxy backend's native configuration (`/etc/honk/config.dae` for `honk` or `/etc/sing-box/config.json` for `sing-box`) whenever the backend starts or reloads and during hourly subscription updates. Running backends reload only when the rendered output changes. Always edit the TOML model rather than generated backend files. Run `orbyt-proxy check` on the router to validate the model without writing files, or `orbyt-proxy render` (`--backend <name>` to target a specific backend) to render and validate via the backend's native checker.

The model under `/etc/orbyt-proxy/*.toml` may be split across any number of files (by concern, secret boundary, or upstream provider) and is merged in lexicographic filename order:

- top-level tables such as `[general]` merge key by key;
- `[[subscription]]`, `[[group]]`, and `[[dns.server]]` entries merge by `name`, allowing attributes of one named entry to span files;
- `[[node]]` definitions and routing/DNS rules concatenate in file and declaration order;
- duplicate scalar assignments across files or missing required fields fail validation with exact entry or file/line diagnostics.

| Table | Keys |
|---|---|
| `[general]` | `log_level` (`error`, `warn`, `info`, `debug`, `trace`; default `info`), `check_url`, `check_interval` (`30s`, `10m`, `1h`), `bootstrap_resolver` (IP and optional port, default `:53`, queried directly to resolve subscription hosts and proxy node hostnames) |
| `[[subscription]]` | `name`, `url` (`http` or `https`), `interval` (refresh period; default `24h`, minimum `1m`), `user_agent` |
| `[[node]]` | `link` (`ss`, `vmess`, `vless`, `trojan`, `anytls`, `hysteria2`/`hy2`, `hysteria`, `tuic`, `juicity`, `socks5`, `socks4`, `socks4a`) and optional `name` (defaults to the URI fragment) |
| `[[group]]` | `name`; `policy` (`urltest` with optional `tolerance` in ms, or `selector`, default `selector`); `nodes` (filter list); `via` (upstream group for chained dialing; default `direct`); `members` (nested groups, `direct`, `block`, appended after matched nodes); `default`; `fallback` (target used when no nodes remain; default `block`) |
| `[route]` | `final` (default `direct`) and ordered `[[route.rule]]` entries |
| `[dns]` | `prefer` (`ipv4` or `ipv6`; `honk` suppresses the non-preferred family when preferred records exist, while `sing-box` returns both and orders its own outbound dials), `final` (default first server), `[[dns.server]]` (`name`, `address` using `udp://`, `tcp://`, `tcp+udp://`, `tls://`, `https://`, `h3://`, or `quic://`, and `via`, default `direct`), and `[[dns.rule]]` (domain matchers, `type`, and `to` naming a server or `reject`) |
| `[api]` | Optional backend control API: `listen`, `secret` (minimum 16 characters), `ui` (`true` enables `honk`'s `doona` or `sing-box`'s dashboard), and `allowed_hosts` (TLS reverse-proxy hostnames permitted for CORS/Host checks) |
| `[geodata]` | `via` (group through which `geoip` and `geosite` datasets are downloaded; default `direct`) |

Each filter in `nodes` selects nodes from `from` (subscription names and/or `"own"`, defaulting to all sources) whose names match regex `name` and do not match `exclude`. Nodes appear `"own"` first, followed by subscriptions in declaration order. Exact duplicate links collapse; colliding display names receive ` 2`, ` 3` suffixes; and nodes that are indistinguishable to the target backend deduplicate under the last matching name across all referencing groups.

Route rules match on `domain`, `domain_suffix`, `domain_keyword`, `domain_regex`, `geosite`, `ip`, `geoip`, `port` (integers or `"8000-8999"` ranges), `source_ip`, `source_port`, `network` (`tcp` or `udp`), `process`, and `unless` (a sub-table of the same keys), routing matching flows to `to` (a group, `direct`, or `block`). A rule applies when every category it sets matches—the destination's name (`domain` to `geosite`), its address (`ip`, `geoip`), and each other key are one category each, and any value of a category will do—unless any one category of `unless` matches. Rules decided purely by IP, port, and process that route to `direct`—with no preceding domain-based rule—keep traffic entirely in the kernel without user-space sniffing. Private networks (RFC 1918, `100.64.0.0/10`, link-local, and unique local addresses) never reach these rules: the firmware leaves them to kernel routing and `fw4` ahead of the model, so no rule can open the LAN or the router to a container or a VPN peer.

When `/etc/orbyt-proxy` contains no `.toml` files, `orbyt-proxy` falls back to the built-in template at `/usr/share/orbyt-proxy` (`feed/utils/orbyt-daemons/files/orbyt-proxy/usr/share/orbyt-proxy`), which seeds `config-init` and routes all traffic direct in the kernel. Firmware images never place files in `/etc/orbyt-proxy`, so A/B upgrades preserve pushed proxy models regardless of how files are named. `geoip` and `geosite` rules consume MetaCubeX `meta-rules-dat` datasets fetched at runtime rather than bundled in the image: backends start immediately even offline, and an unfetched list matches nothing while the domains and addresses beside it in its rule still apply, until background downloads succeed (`honk` updates geodata when `[api]` is enabled; `sing-box` fetches `.srs` rule-sets through `[geodata] via` on startup and retries failed downloads every minute).

`orbyt-proxy` fetches due subscriptions every hour and each time the WAN comes up, directly over sockets carrying the proxy bypass mark, resolving hosts via `bootstrap_resolver` (or WAN DNS), trying IPv4 then IPv6 within a 60-second total deadline including redirects. Each subscription's last valid link list is cached in `/etc/orbyt-proxy-cache`: HTTP errors, truncated bodies, or responses containing zero share links preserve the cached copy for the next hourly retry. Unsupported or malformed nodes are omitted individually and logged (`logread -e orbyt-proxy`) so a single bad link never invalidates the configuration:

| Backend | Omitted node types and options |
|---|---|
| `sing-box` | Juicity, VLESS encryption, ECH, XHTTP/mKCP/QUIC transports, HTTP-header TCP obfuscation, and Shadowsocks plugins other than `obfs` and `v2ray-plugin` |
| `honk` | Hysteria v1, SOCKS4/4a, transports other than TCP/WebSocket/gRPC/XHTTP, HTTP-header TCP obfuscation, VMess with certificate verification disabled, all Shadowsocks plugins, and Shadowsocks ciphers outside AES-GCM, ChaCha20-Poly1305, and SS-2022 |

### Multi-hop chains

Setting `via` on a group dials that group's `nodes` through the node selected by the referenced upstream group, exposing only the final hop's address to the destination:

```toml
[[group]]
name = "hk"
policy = "urltest"
nodes = [{ name = "HK|香港" }]

# Dial matching own nodes through whichever node group "hk" selects.
[[group]]
name = "us-isp"
nodes = [{ from = ["own"], name = "^US-ISP" }]
via = "hk"
```

`via` applies only to the group's matched `nodes`; entries listed in `members` retain their own dialing paths, and `via` groups can themselves chain up to four hops (and eight group-nesting levels). Cycles or deeper chains fail validation on both backends. Chained outbounds appear in backend configs, UIs, and logs as `<node> via <group>`.

`sing-box` supports arbitrary multi-hop combinations across all supported protocols. `honk` restricts certain protocols and transports from running behind a relay; `orbyt-proxy` omits incompatible chained nodes from the `via` group (never falling back to direct dialing from the router) and records the exact reason:

- AnyTLS;
- VLESS with flow control (XTLS Vision), encryption, or multiplexing;
- XHTTP transport under any protocol;
- nodes requiring DNS ECH lookup, and legacy whole-URI Base64 VMess/VLESS links;
- QUIC protocols (Hysteria 2, TUIC, Juicity) whenever any preceding hop lacks UDP relay support (VMess/VLESS with `udp=0`, or Shadowsocks/SOCKS5/AnyTLS beyond the first hop).

Behavioral differences between backends on chains:

| Aspect | `sing-box` | `honk` |
|---|---|---|
| `urltest` latency probes with `via` | Probes end-to-end through the full chain | Probes only as far as the preceding hop |
| UDP forwarding through chains | Supported whenever every hop carries UDP | Supported when the final hop is Trojan, VLESS, or QUIC (chained Shadowsocks, SOCKS5, and VMess carry TCP only) |
| Node shared between direct and chained groups | Probed independently per path | Shares direct probe health; keep unreachable final-hop nodes out of non-`via` groups |

### Router-originated traffic and lifelines

Proxy rules govern router-originated traffic (`orbyt-sync`, `apk`, DDNS, ACME) alongside LAN, container, and VPN traffic (`honk` attaches to `pppoe-wan` and `cgroup2`; `sing-box` routes local egress into `sing-box0`). Outbound connections from the backend itself bypass redirection. Built-in firmware rules precede user rules so core connectivity and remote management lifelines always go direct even if all proxy nodes are unreachable:

| Direct lifeline | Rationale |
|---|---|
| `udhcpc`, `odhcp6c`, `ntpd` | WAN lease acquisition and system clock synchronization required for TLS validation |
| `dnsmasq` | Fallback queries to WAN DNS servers when the proxy DNS listener is unavailable |
| `tailscaled`, `derper`, `cloudflared` | Out-of-band remote management, and relaying for the tailnet, independent of proxy health |
| WireGuard (`wg0`) | Kernel tunnel packets carry `option fwmark '0x100'` (`ORBYT_PROXY_BYPASS_MARK` in `/lib/functions/orbyt-proxy.sh`), bypassing the proxy while LAN packets using the same port still follow proxy rules |

### Backend control API and dashboard

`honk`'s native API (and embedded `doona` UI) and `sing-box`'s gRPC-Web API (and bundled `/usr/share/sing-box-dashboard` UI at `/dashboard/`) remain disabled unless `[api]` is configured with a static `secret` token. Firmware overrides permanently disable password login, unauthenticated loopback access, external UI downloads, and remote configuration writes, and `fw4` restricts the API port strictly to the `lan` zone.

When exposing the API behind an HTTPS reverse proxy such as a Cloudflare Tunnel, list the public hostname in `allowed_hosts` so Host and Origin checks accept requests from `https://<hostname>` alone, and protect the public hostname with an external access policy (such as Cloudflare Access) in addition to the bearer token:

```toml
[api]
listen = "0.0.0.0:9527"
secret = "<a-random-token-at-least-16-chars>"
ui = true
allowed_hosts = ["proxy.example.com"]
```

### Selecting and switching backends

One backend runs at a time: `sing-box` (the default) or `honk`. The active selection lives on the router in `/etc/config/orbyt-proxy` (`option backend`), which `config-push` never changes: it refuses a `uci/orbyt-proxy.uci.tmpl`. Non-selected backend init scripts refuse to start. Switch backends from **Services → Proxy** or via CLI:

```sh
orbyt-proxy use honk   # or: orbyt-proxy use sing-box
```

`orbyt-proxy use` validates and renders the model for the target backend before changing state; if rendering fails, the running backend continues undisturbed. Otherwise it updates the selection, stops and disables the previous backend, and preserves the prior enabled and running state on the new backend. Key architectural trade-offs between the two backends:

- `honk` keeps domain-matched direct flows in the kernel via eBPF, preserves active proxied connections across reloads, falls back cleanly when all `urltest` nodes fail, and bypasses `conntrack` on proxied flows (so `nlbwmon` counts direct traffic only; [services.md](services.md));
- `sing-box` handles domain-sniffed flows in user space via TUN (`sing-box0`), resets proxied connections on reload, strips Multipath TCP options on LAN SYN packets, cleans up its routing rules and nftables tables immediately on exit, and routes proxied flows through `conntrack` so `nlbwmon` attributes per-device proxy traffic accurately.

### Proxy web page

**Services → Proxy** provides a unified status and control view across both backends: active datapath status, subscription node counts and refresh timestamps, omitted nodes with reasons, a link to the active backend's dashboard when `[api]` is enabled, and separate engine and backend logs. It supports starting, stopping, restarting, toggling boot autostart, forcing an immediate subscription refresh (`orbyt-proxy update --all`), and switching backends. `orbyt-proxy status` emits the same state as redacted JSON (omitting subscription URLs, share links, and API secrets). Concurrent engine mutations serialize on an exclusive lock while the UI marks the service busy.

## Pushing configuration

Pin the router's Ed25519 SSH host key once over a trusted LAN connection:

```sh
just config-trust 10.0.0.1
```

Compare the printed SHA-256 fingerprint against `dropbearkey -y -f /etc/dropbear/dropbear_ed25519_host_key` on the router's console or web terminal before committing `known_hosts`. Host keys persist across upgrades; any host-key mismatch aborts `config-push`.

Deploy configuration with:

```sh
just config-push 10.0.0.1 --identity ~/.ssh/orbyt
```

`config-push` authenticates exclusively as `root` via SSH public key against the exact host key in `known_hosts`, ignoring `~/.ssh/config` and user `known_hosts` files:

1. **Local decryption and staging.** Secrets decrypt into an owner-only (`0700`) system temporary directory (never `$ORBYT_WORKDIR`) cleaned up unconditionally on exit. Secret formats are validated locally (`https` Tailscale login server URL, valid POSIX account names for SMB users, single-line passwords) before uploading to `/var/run/orbyt-push`.
2. **Pre-flight validation without side effects.** Before modifying live configuration, the router validates every changed service: `orbyt-proxy` and the selected backend's `init.d check` validate the proxy model; UCI batches run against an isolated staging copy; SMB usernames are checked against system accounts; Pod changes verify `/mnt/data` is mounted; and any uncommitted CLI (`uci changes`) or pending LuCI web-session edits on targeted UCI packages abort the push cleanly before any file changes.
3. **Ordered service application.** After recording a 15-second baseline of pre-existing flapping daemons (such as `cloudflared` before WAN dial-up), the router applies `network` first (waiting up to 60 seconds for WAN connectivity), `proxy` second (fetching subscriptions and rendering backend config), and remaining changed services in lexicographic order (`uci` commits only pushed packages; `pods` pulls missing container images before replacing changed Pods).
4. **Health verification.** After reloading each service, the router verifies service-specific readiness checks and confirms that all previously healthy daemons remain running without unexpected restarts across procd's full trigger and stop-timeout window (13 seconds under default timeouts).
5. **Reachability confirmation and automatic rollback.** A pushed service is finalized only after the workstation confirms status over a freshly opened SSH connection (probed every 2 seconds). If a service fails its readiness check or cuts off SSH connectivity for 60 seconds, the router automatically restores that service's exact pre-push files, UCI state, login state, and boot switches, reloads it, and reports the failure.

### Detached execution and LAN address migration

Once uploaded, the push executes autonomously on the router independent of the initial SSH session, while the workstation polls progress (reconnecting for up to 20 minutes across network restarts). Interrupting `config-push` with `Ctrl-C` during validation aborts cleanly with zero changes; interrupting during service application causes the router to roll back the in-progress service after the 60-second reachability timeout. Push logs and status remain in `/var/run/orbyt-push` (`log`, `state`) until the next push, while all uploaded secrets are deleted immediately.

If power loss interrupts an active service transition, pre-push backups stored in `/etc/orbyt-push` (`0700`) are restored automatically on the next boot before services start; Pod manifests, which are on the data disk, follow once it is mounted, before any Pod starts. Concurrent pushes are rejected with the active push's client address and start timestamp.

When changing the router's LAN subnet, pass `--new-host` after assigning a temporary alias in the new subnet on your workstation interface:

```sh
just config-push 10.0.0.1 --identity ~/.ssh/orbyt --new-host 10.0.7.1
```

If the workstation does not confirm reachability at `--new-host` within 60 seconds, the router rolls back to its previous LAN address automatically.

### Removing resources and UCI sections

SMB users and Pods removed from `orbyt-config` are deleted on the next push (accounts and SMB passwords for users, leaving share files intact; Pod declarations and containers for Pods, leaving mounted data directories intact). Manually created local accounts and Pods are untouched.

Because UCI templates are imperative command batches, removing a line from a `.uci.tmpl` file does not delete an existing UCI setting on the router. Delete sections idempotently by creating-then-deleting them so repeated pushes succeed:

```
set network.phone=wireguard_wg0
delete network.phone
```

Reset UCI lists cleanly with `del_list` (or section recreation) before `add_list`, and always use named sections (`set network.phone=wireguard_wg0`) rather than anonymous `uci add`.

### Interaction with Tailscale and LuCI

`config-push` authenticates Tailscale via `tailscale up --reset --force-reauth --auth-key=file:<path>`, deleting the root-only key file immediately afterward; run pushes over the LAN rather than over Tailscale because `--force-reauth` briefly resets tailnet sessions. Tailscale re-authentication runs only when `tailscale.auth_key` or `tailscale.login_server` changes, leaving interim UI adjustments on **VPN → Tailscale** intact (or delegating Tailscale entirely to LuCI when `tailscale.auth_key` is omitted). A push that does re-authenticate sets the node's preferences anew, which turns Peer Relay off; the DERP server's settings are UCI and follow `uci/derper.uci.tmpl`.

Pushed state persists across A/B upgrades: `/etc/config/*`, `/etc/orbyt-proxy`, `/etc/orbyt-proxy-cache`, `/etc/rc.d` enablement links, `/etc/tailscale`, `/etc/derper`, `/etc/orbyt-config` push digests, and SMB user accounts.

## Managing the post-quantum `age` key

All repository secrets encrypt to a hybrid post-quantum `age` recipient (`ML-KEM-768` + `X25519`, `age1pq1...`) so captured ciphertexts remain resistant to quantum decryption. `config-init` locates or generates the key at `$SOPS_AGE_KEY_FILE`, `$XDG_CONFIG_HOME/sops/age/keys.txt`, `~/Library/Application Support/sops/age/keys.txt` (macOS), or `~/.config/sops/age/keys.txt` (Linux), selecting the first post-quantum identity and rejecting legacy-only `X25519` key files (always pass `-pq` to `age-keygen`, 1.3 or later, which makes an `X25519` key without it).

- **Offline backup:** store a copy of `AGE-SECRET-KEY-PQ-1...` on offline media or in a secure password manager immediately; losing it locks the repository permanently.
- **Restore:** write the secret key line to the SOPS key file with mode `0600` and verify `age-keygen -y <key-file>` matches `.sops.yaml`.
- **Key rotation:** generate a new key (`age-keygen -pq -o new.txt`), append it to your active `keys.txt` alongside the old key, update `.sops.yaml` to the new `age1pq1...` recipient, run `sops updatekeys -y <file>` and `sops rotate -i <file>` on every encrypted file, verify zero remaining references to the old recipient and clean decryption, commit, back up the new key, and remove the old key from `keys.txt` (retain the old backup if historical Git commits remain encrypted to it, and rotate underlying service credentials if the old key was compromised).
- **Backup recipient:** generate a second offline key (`age-keygen -pq -o`), list both comma-separated recipients in `.sops.yaml`, and run `sops updatekeys` across all encrypted files so either key can decrypt the repository.
