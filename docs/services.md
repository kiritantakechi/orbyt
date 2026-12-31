# Services

Beyond core routing and firewalling, Orbyt provides optional services backed by an external USB SSD data disk: Podman application containers, SMB3 file sharing, WireGuard and Tailscale VPNs, dynamic DNS, ACME certificates, Cloudflare Tunnel connectivity, a browser-based root terminal, per-device traffic accounting, port mapping, and Prometheus node metrics. Write-intensive workloads live exclusively on the USB data disk so the boot disk (microSD on NanoPi R4S, eMMC on NanoPi R6S) holds read-only firmware and compact UCI configuration. Without a data disk attached, routing, NAT, firewalling, DNS, VPNs, and transparent proxying continue operating normally while storage-backed services wait idly for the mount.

## Web interface

LuCI (`http://10.0.0.1` on the LAN) ships with Orbyt's custom theme, **Corona** (`luci-theme-corona`): a collapsible sidebar beneath the Orbyt mark, breadcrumb header with pending UCI change badge, and flat surface cards in responsive light and dark modes (emerald accent on pale slate in light mode and deep navy in dark mode). Zero fonts, scripts, stylesheets, or images load from external hosts.

- **Navigation and search:** sidebar menu groups fold independently and persist state per browser; pressing `/` focuses the instant menu filter, and `Enter` navigates to the top match. Theme mode (`Automatic`, `Light`, or `Dark`) and logout sit in the sidebar footer. Below `1200px` the sidebar collapses into a slide-out drawer; below `600px` wide tables scroll cleanly within cards or stack fields without horizontal page overflow.
- **Native widget and graph integration:** Corona renders custom line glyphs for LuCI device, port, and signal icons and themes realtime SVG graphs, firewall zone badges, and `qosify` traffic classes across light and dark modes while leaving upstream LuCI views unmodified. Stock `luci-theme-bootstrap` remains installed and selectable under **System → System → Language and Style → Design**, with any user choice preserved across upgrades.

Custom management pages are packaged as isolated LuCI applications sharing `luci-lib-page`:

| Page | Package | Capabilities |
|---|---|---|
| System → Boot slots | `luci-app-orbyt` | Active slot, confirmation/trial/fallback state, last health-check report, manual slot switch, and health-check/trial timeouts |
| System → Release updates | `luci-app-orbyt` | Running firmware version, local `/mnt/data/repo` releases, sync status, manual sync, slot upgrade, channel selection, and retention count |
| System → Terminal | `luci-app-orbyt` | Browser-based `xterm.js` root shell over authenticated `ubus` ([Web terminal](#web-terminal)) with session reconnect |
| Services → Proxy | `luci-app-orbyt-proxy` | Active backend (`sing-box` or `honk`), subscription node counts and refresh times, omitted nodes, backend UI link, separate engine/backend logs, start/stop/restart/autostart, immediate subscription update, and backend switch |
| Services → Data disk | `luci-app-orbyt` | Mounted Btrfs UUID, capacity usage, subvolume snapshots, manual snapshot trigger, and USB disk initialization or adoption |
| Services → Containers | `luci-app-orbyt` | Declared Podman Pods, container states and IPs, start/stop/restart, container logs, read-only YAML manifest viewer, and `apply` replay |
| Network → Full-cone NAT | `luci-app-einat` | `einat` attachment state and WAN public IP, target WAN interface, and public port range |
| VPN → Tailscale | `luci-app-tailscale` | Node login/connection state, advertised subnet routes, exit-node approval, peer table (direct, peer-relay, or DERP path), interactive URL or auth-key login, logout, connect/disconnect, UDP Peer Relay, and local DERP/STUN server with Dual-Mode TLS and copyable Tailscale JSON / Headscale YAML snippets |

Irreversible or disruptive operations—slot switching, firmware upgrades, disk formatting (requiring full device-path confirmation), backend switching, and logout—always prompt for confirmation first. After triggering a slot switch or firmware upgrade, the page monitors reboot progress and reloads automatically once the new session comes online (or surfaces error output if the reboot aborted). Full Simplified Chinese localization is included across every view and library module.

## Data disk

One external USB SSD formatted with Btrfs and mounted by filesystem UUID at `/mnt/data` (`nosuid,nodev,compress=zstd:3,noatime,space_cache=v2`), independent of physical USB port or `/dev/sdX` enumeration:

| Subvolume path | Contents |
|---|---|
| `/mnt/data/containers` | Podman image/container storage, Pod manifests (`pods/`), and persistent container volumes |
| `/mnt/data/downloads` | Shared download staging for application containers |
| `/mnt/data/shares` | `ksmbd` SMB3 network share root |
| `/mnt/data/logs` | Persistent syslog file (`messages`), rotated at 64 MiB |
| `/mnt/data/.snapshots` | Read-only daily snapshots (`<subvolume>/<UTC-timestamp>`) |

### Initializing or adopting a disk

`orbyt-data init` formats a blank USB drive as the data disk (prompting for the exact device path before erasing), whereas `orbyt-data adopt` mounts an existing `orbytdata` Btrfs volume without reformatting (for example, after a factory reset):

```sh
orbyt-data init             # list attached USB disks (device, size, model, adoptable flag)
orbyt-data init /dev/sda    # format /dev/sda after interactive confirmation
orbyt-data adopt /dev/sda   # register and mount an existing Orbyt data disk by UUID
orbyt-data status           # display mount state and subvolumes
```

Both operations are available under **Services → Data disk** and serialize on an exclusive lock so concurrent formatting or adoption attempts are rejected safely.

### Mount lifecycle and graceful degradation

`orbyt-containers`, `ksmbd`, and persistent `logd` file logging start only after `/mnt/data` mounts and stop cleanly on unmount. A disk that drops out and is back at once restarts what ran from it, which ends open SMB sessions. `/mnt` itself sits on a 1 MiB `tmpfs`, guaranteeing that stray writes while unmounted never touch the boot disk.

The transparent proxy runs with or without the data disk, placing its mutable cache and geodata directory on `/mnt/data/sing-box` or `/mnt/data/honk` when the disk is mounted and takes writes and in RAM (`/tmp`) otherwise, including on a full or read-only disk until the next start or reload; hotplug mount/unmount events automatically transition a running proxy backend onto or off the disk while leaving a stopped backend stopped. Proxy subscription link caches (`/etc/orbyt-proxy-cache`) reside on the boot disk so subscription routing works offline without a USB drive.

### Snapshots

At 03:17 local router time daily ([ops.md](ops.md)), `cron` captures read-only snapshots of `containers` and `shares` (`orbyt-snap now`) and prunes its own snapshots beyond the seven most recent active snapshot days (`orbyt-snap prune`), leaving alone any you keep under another name, logging outcomes under `orbyt-snap`. Trigger or list snapshots manually at any time:

```sh
orbyt-snap now              # create read-only snapshots of containers and shares
orbyt-snap list shares      # list shares snapshots, oldest first
```

### Restore a file from a snapshot

Each snapshot is a read-only Btrfs subvolume tree; copy files or directories directly back into the live subvolume:

```sh
file=photos/cat.jpg
snapshot=$(orbyt-snap list shares | tail -n 1)
cp -a "${snapshot}/${file}" "/mnt/data/shares/${file}"
```

Whole directories restore identically with `cp -a`.

### USB-to-SATA UAS quirks

Both boards drive USB 3 storage via USB Attached SCSI (`uas`). If a third-party USB-to-SATA bridge resets repeatedly under heavy load (`uas_eh_abort_handler` or `reset SuperSpeed USB device` in `dmesg`), pin that enclosure's `idVendor:idProduct` (from `/sys/bus/usb/devices/*/{idVendor,idProduct}`, such as `152d:0578`) to Bulk-Only Transport (`u`) and preserve `/etc/modules.conf` across upgrades:

```sh
echo 'options usb-storage quirks=152d:0578:u' >>/etc/modules.conf
echo /etc/modules.conf >>/etc/sysupgrade.conf
reboot
```

## Application containers

Podman runs rootful application containers (such as qBittorrent, kept completely out of the base firmware image) using `crun` and `netavark` with storage on `/mnt/data/containers`. Bridge `podman0` (`10.0.10.0/24`, gateway `10.0.10.1`, configured via `/usr/share/orbyt-containers/networks/podman.json`) belongs to dedicated `fw4` zone `podman`—allowing egress to `wan` and inbound connections from `lan`, `wg`, and `tailscale`, while blocking container-initiated connections into internal networks. Netavark's own firewall driver is disabled (`firewall_driver = "none"`) so container traffic uses `einat` (or masquerade fallback) and follows the transparent proxy's rules identically to LAN hosts.

### Declaring a Pod

Place Kubernetes Pod YAML manifests at `/mnt/data/containers/pods/<name>.yaml` (typically managed encrypted via `config-push`; see [ops.md](ops.md)). Once `/mnt/data` mounts, `orbyt-containers` reconciles declarations via `podman kube play`:

- unchanged Pods start without recreation;
- modified Pods pull missing images while the existing Pod continues running, replacing the Pod only after pulls succeed;
- failed pulls (such as at boot before PPPoE connects) retry with exponential backoff from 1 minute up to 1 hour;
- removed YAML declarations tear down and remove their corresponding Pods.

Pass extra `podman kube play` flags (such as a static container IP) in `<name>.options` beside the YAML file:

```yaml
# /mnt/data/containers/pods/torrent.yaml
apiVersion: v1
kind: Pod
metadata:
  name: torrent
spec:
  containers:
    - name: qbittorrent
      image: lscr.io/linuxserver/qbittorrent:latest
      volumeMounts:
        - name: downloads
          mountPath: /downloads
        - name: config
          mountPath: /config
  volumes:
    - name: downloads
      hostPath:
        path: /mnt/data/downloads
    - name: config
      hostPath:
        path: /mnt/data/containers/torrent
        type: DirectoryOrCreate
```

```sh
echo --ip=10.0.10.20 >/mnt/data/containers/pods/torrent.options
orbyt-containers apply
```

### Exposing a container port on WAN

Forward WAN ports to a Pod's static IP using `fw4` redirects, choosing an external port outside `einat`'s `20000-29999` dynamic NAT range:

```sh
uci -q batch <<'EOF'
set firewall.torrent=redirect
set firewall.torrent.name='torrent'
set firewall.torrent.src='wan'
set firewall.torrent.src_dport='51413'
set firewall.torrent.dest='podman'
set firewall.torrent.dest_ip='10.0.10.20'
set firewall.torrent.dest_port='51413'
set firewall.torrent.proto='tcp udp'
commit firewall
EOF
/etc/init.d/firewall reload
```

LAN and WireGuard clients reach containers directly at `10.0.10.x`; Tailscale peers reach them when `10.0.10.0/24` is advertised as a subnet route.

## SMB file sharing

In-kernel `ksmbd` exports `/mnt/data/shares` as `shares` strictly on the `lan` interface, enforcing SMB 3.0+ and authenticated per-user accounts (no SMB1, no anonymous guest access, and zero preset credentials). When `/mnt/data` is unmounted, `ksmbd` stops immediately.

Provision share accounts via `config-push` ([ops.md](ops.md)) or manually with non-login system accounts:

```sh
echo 'alice:x:1000:1000::/var:/bin/false' >>/etc/passwd
echo 'alice:x:1000:' >>/etc/group
ksmbd.adduser -a alice          # prompts for SMB password
chown alice:alice /mnt/data/shares
/etc/init.d/ksmbd restart
```

Unrelated UCI reloads and brief LAN link flaps preserve active SMB sessions and in-flight file transfers ([patches.md](patches.md)). While shares are active, `orbyt-discovery` runs as an unprivileged procd instance bound to `ksmbd` (packages patch 0019), announcing the router to Windows Explorer via WS-Discovery and to macOS Finder via mDNS/DNS-SD (`_smb._tcp`) on LAN IPv4 and IPv6 ULA addresses only (never advertising volatile ISP-delegated IPv6 prefixes). Clients can also connect directly at `\\10.0.0.1\shares` or `smb://10.0.0.1/shares`.

## WireGuard and Tailscale VPNs

Both VPNs occupy dedicated `fw4` zones (`90-orbyt-defaults`) forwarding symmetrically to `lan`, `podman`, and `wan` while restricting router-input traffic to DNS (`53/tcp`, `53/udp`) so SSH, LuCI, and SMB remain LAN-only. LAN hosts can likewise initiate unmasqueraded TCP/UDP connections to WireGuard peers (`AllowedIPs` covering `10.0.0.0/24`) and Tailscale peers (`--accept-routes`).

- **WireGuard (`wg0`, kernel module, UDP `51820`, router `10.0.80.1/24`)**: ships disabled with zero keys until `config-push` populates `network.wg0.private_key` and `wireguard_wg0` peers. Peers resolve `.internal` and external DNS via `10.0.80.1` and traverse the transparent proxy identically to LAN hosts, while encrypted outer WireGuard packets carry `fwmark 0x100` to bypass the proxy directly ([ops.md](ops.md)). Full-tunnel IPv4 peers specifying `AllowedIPs = 0.0.0.0/0, ::/0` prevent IPv6 leakage outside the tunnel because `wg0` drops unrouted IPv6 cleanly.
- **Tailscale (`tailscale0`, nftables mode, UDP `41641`, packet mark mask `0x00ff0000` in `config/marks.tsv`)**: log in via **VPN → Tailscale** (interactive URL or auth key, against Tailscale or Headscale), via `config-push`, or over SSH:

```sh
tailscale up --advertise-routes=10.0.0.0/24,10.0.10.0/24 --advertise-exit-node --accept-dns=false
```

Keep `--accept-dns=false` so `dnsmasq` remains authoritative on the router; configure `10.0.0.1` as a split-DNS nameserver for `internal` in your tailnet admin console so remote peers resolve `<host>.internal`.

- **Tailscale UDP Peer Relay (`--relay-server-port`, `--relay-server-static-endpoints`)**: configured via `tailscale set` under **VPN → Tailscale → Settings → Peer relay** (and preserved automatically across LuCI logins, which reapply `tailscale set` after `tailscale up --reset`). Turns a router with a public IPv4/IPv6 WAN address or full-cone NAT into a direct UDP relay for tailnet peers behind symmetric NATs.
- **Native DERP and STUN relay (`derper`, `/etc/config/derper`, `uci/derper.uci.tmpl`)**: ships **disabled by default** (`TCP 8443`, `STUN UDP 3478` when enabled under **VPN → Tailscale → DERP server** or `config-push`), bypassing the transparent proxy directly ([ops.md](ops.md)):
  - **Client verification (`--verify-clients`, on by default):** queries the local `tailscaled` daemon over `/var/run/tailscale/tailscaled.sock` so only authorized peers of the router's tailnet may relay through `derper`; disabling it surfaces an explicit public-relay warning in LuCI.
  - **Dual-Mode manual TLS (`-certmode=manual`, `-http-port=-1`):** `/usr/libexec/orbyt-derper-prepare` inspects `/etc/ssl/acme/` for an unexpired exact or `*.<parent>` wildcard certificate matching the effective hostname, staging it automatically and reloading `derper` on `acme.issue` and `acme.renew`. When no matching ACME certificate exists, it generates and persists a 397-day ECDSA P-384 self-signed certificate in `/etc/derper/selfsigned/` (defaulting to `<router-hostname>.derp.internal` when `hostname` is blank so `CertName: "sha256-raw:<digest>"` stays constant across dynamic WAN IP changes while live WAN IPv4/IPv6 addresses—with `"none"` for any absent family on single-stack WANs—populate the copyable Tailscale ACL `derpMap` JSON and Headscale `regions` YAML snippets).
  - **Dynamic WAN firewall sets:** `/usr/libexec/orbyt-tailscale-firewall` atomically reconciles `@tailscale_relay_tcp` and `@tailscale_relay_udp` in `table inet fw4` via `nft -f -` without reloading `fw4` (and repopulates them across `fw4` reloads via `/usr/share/orbyt-derper/firewall.include` registered by `84-orbyt-derper`), opening ports on WAN only while the corresponding DERP, STUN, or Peer Relay service is active and rejecting ports that collide with router services or `einat`'s dynamic NAT range.

## Dynamic DNS

`ddns-scripts` with the Cloudflare v4 API updates `A` (`wan4`) and `AAAA` (`wan6`) records whenever WAN connects or changes address, plus a 10-minute verification loop (**Services → Dynamic DNS**). Firmware images ship zero DDNS sections; `uci/ddns.uci.tmpl` ([ops.md](ops.md)) provides both templates disabled:

1. Create a zone-scoped Cloudflare API token (**Edit zone DNS**) and store it in `cloudflare.api_token`.
2. Pre-create the `A` and/or `AAAA` records in Cloudflare DNS.
3. Set `domain` (`host@zone`, such as `home@example.com`), `lookup_host` (`home.example.com`), and `enabled='1'` in `uci/ddns.uci.tmpl`, then run `just config-push`.

Current record values are queried directly from Cloudflare's API (supporting orange-cloud proxied records) and updated only when changed. API tokens remain mode `0600` in `/etc/config/ddns` and never appear in `argv` or logs ([patches.md](patches.md)).

## Post-quantum key exchange

All base-image TLS consumers—`uhttpd` and `uclient-fetch` via `ustream-ssl`, `apk`, `curl`, and `wget`—link OpenSSL (`mbedTLS` is excluded) and negotiate hybrid post-quantum `X25519MLKEM768` by default while falling back seamlessly to `X25519` with legacy peers. Dropbear SSH likewise supports `mlkem768x25519-sha256` (OpenSSH 10+ default) and `sntrup761x25519-sha512` (OpenSSH 9 default).

## ACME certificates

`acme.sh` issues and renews publicly trusted ECDSA P-384 (`ec384`) certificates via Cloudflare DNS-01 challenges without exposing inbound WAN ports (**Services → ACME certificates**). Enable `uci/acme.uci.tmpl` ([ops.md](ops.md)):

1. Store a zone-scoped **Edit zone DNS** token in `cloudflare.api_token`.
2. Set `account_email`, `domains` (such as `router.example.com`), and `enabled='1'` in `uci/acme.uci.tmpl`.
3. Point `uhttpd` at the issued certificate in `uci/uhttpd.uci.tmpl`:

   ```
   set uhttpd.main.cert='/etc/ssl/acme/router.example.com.fullchain.crt'
   set uhttpd.main.key='/etc/ssl/acme/router.example.com.key'
   ```

   and resolve the hostname on the LAN via `uci/dhcp.uci.tmpl`:

   ```
   set dhcp.router=domain
   set dhcp.router.name='router.example.com'
   set dhcp.router.ip='10.0.0.1'
   ```

   All three templates can deploy in a single `config-push`: `uhttpd` picks up the issued certificate automatically once DNS-01 validation finishes (~1 minute), and `set uhttpd.main.redirect_https='1'` optionally redirects HTTP to HTTPS.

Nightly cron checks renew certificates according to ACME ARI/expiry windows (~60 days into a 90-day lifetime) and reload `uhttpd` automatically. Cloudflare tokens stay root-only (`0600`) and never appear in process arguments or verbose logs ([patches.md](patches.md)).

## Cloudflare Tunnel

`cloudflared` connects outbound to Cloudflare's edge to publish router or LAN services without opening inbound WAN ports (**VPN → Cloudflare Zero Trust Tunnel**). Firmware images start with no tunnel configured; enable `uci/cloudflared.uci.tmpl` ([ops.md](ops.md)):

1. Create a remotely managed tunnel in the Cloudflare Zero Trust dashboard and store the `eyJ...` connector token in `cloudflare.tunnel_token`.
2. Set `enabled='1'` in `uci/cloudflared.uci.tmpl` and run `just config-push`.
3. Map public hostnames in the Cloudflare dashboard (such as `http://localhost:80` for LuCI or `http://10.0.0.20:8080` for a LAN server), placing a **Cloudflare Access** policy in front of administrative endpoints before saving.

`cloudflared` runs as a dedicated unprivileged user with zero Linux capabilities, bypasses the transparent proxy directly, logs exclusively to bounded syslog (`logread -e cloudflared`), and receives its token via environment variables rather than `argv` ([patches.md](patches.md)).

## Web terminal

**System → Terminal** provides a full interactive `root` shell inside LuCI rendered by `xterm.js` and served by `orbyt-terminal` over `uhttpd`'s authenticated `ubus` endpoint—opening zero extra TCP ports and inheriting LuCI's session authentication, HTTPS certificate, and any fronting Access policy.

`orbyt-terminal` enforces session isolation (only the LuCI session that opened a PTY may write to, resize, or close it), caps unacknowledged in-flight output at ~256 KiB so stalled browsers exert backpressure on the PTY instead of exhausting router RAM, allows up to 8 concurrent sessions, and retains disconnected sessions for 30 seconds for seamless tab reconnection before sending `SIGHUP`/`SIGKILL`.

## Per-device traffic accounting

**Services → Bandwidth Monitor** (`nlbwmon`) tracks per-device IPv4 and IPv6 byte/packet counters across LAN subnets from kernel `conntrack` entries (including software-offloaded flows), persisting compressed monthly databases in `/etc/nlbwmon` across hourly checkpoints, clean shutdowns ([patches.md](patches.md)), and A/B upgrades without requiring the data disk.

- **Interaction with transparent proxy backends:** `sing-box` routes proxied connections through `conntrack`, so `nlbwmon` attributes both direct and proxied bytes accurately per LAN client. `honk` intercepts proxied flows at TC eBPF prior to `conntrack`, so while `honk` is active `nlbwmon` reflects direct kernel-forwarded traffic only (a lower bound; proxied bytes are never misattributed to synthetic private-IP entries because accounting is restricted strictly to configured LAN subnets).

To include additional local interfaces or VPN subnets, declare them in `uci/nlbwmon.uci.tmpl` ([ops.md](ops.md)):

```
del_list nlbwmon.@nlbwmon[0].local_network='guest'
add_list nlbwmon.@nlbwmon[0].local_network='guest'
```

## Full-cone NAT

`einat` provides eBPF endpoint-independent mapping and filtering (full-cone NAT44) for TCP, UDP, and ICMP on `pppoe-wan` (**Network → Full-cone NAT**), while `fw4` kernel masquerade handles other IP protocols and non-`einat` WAN interfaces (such as DHCP WANs unless `einat.config.ifname` is updated).

`/usr/libexec/einat-start` installs nftables table `ip einat` to bypass `fw4` masquerade only while `einat` runs, removing the table immediately whenever `einat` exits so outbound connectivity falls back instantaneously to masquerade while `procd` respawns `einat` every 5 seconds.

## Port mapping

`miniupnpd` (**Services → UPnP IGD & PCP**) implements UPnP IGD, NAT-PMP, and PCP (including IPv6 PCP firewall pinholes). It ships **disabled by default** so LAN devices cannot open unsolicited inbound ports unless explicitly enabled (`set upnpd.config.enabled='1'` in `uci/upnpd.uci.tmpl`).

When enabled, clients may map only their own IP address on ports `>= 1024` outside `einat`'s `20000-29999` dynamic range (enforced for both IPv4 mappings and IPv6 PCP pinholes; [patches.md](patches.md)). Active leases survive `fw4` reloads, WAN PPPoE redials, and `miniupnpd` restarts.

## Prometheus metrics

`prometheus-node-exporter-ucode` serves Prometheus text metrics at `http://10.0.0.1:9101/metrics` on the LAN only (blocked on WAN), exporting CPU, memory, network interface, mounted filesystem, and SoC `hwmon` (`rockchip-thermal`) telemetry without requiring the data disk.

## Daemon privilege separation

Network-facing daemons run under `procd` `ujail` capability bounding sets (`/etc/capabilities/<name>.json`) with `no_new_privs` enforced:

| Daemon | User | Retained capabilities |
|---|---|---|
| `honk` | `root` | `CAP_BPF`, `CAP_PERFMON`, `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE`, `CAP_SYS_ADMIN` |
| `sing-box` | `sing-box` | `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE`, `CAP_SYS_PTRACE`, `CAP_DAC_READ_SEARCH` (`/proc` process-rule matching) |
| `tailscaled` | `root` | `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE` |
| `derper` | `derper` | `CAP_NET_BIND_SERVICE` |
| `cloudflared` | `cloudflared` | none |
| `orbyt-discovery` | `orbyt-discovery` | none |

Inspect any running daemon's live credentials on the router via `grep -E '^(Uid|Cap|NoNewPrivs)' /proc/$(pidof honk-core)/status`.
