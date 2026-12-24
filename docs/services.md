# Services

The router's services beyond routing (r4s-services): a USB SSD as the data disk, app containers, SMB file sharing, WireGuard and Tailscale, and metrics for Prometheus. Everything that writes a lot lives on the data disk; the boot disk (the R4S's SD card, the R6S's eMMC) holds the system only. Without the data disk the router routes, filters, translates, proxies and resolves as before, and the services that keep their data there wait for it.

## The web interface

LuCI, at `http://10.0.0.1` from the LAN, wears the image's own theme, Corona (`luci-theme-corona`): a sidebar under Orbyt's mark and name, a thin header with the page's place and LuCI's pending changes, and each section as a flat card (white on a pale ground in light, night navy in dark, emerald as the one action color). The overview is in rows of cards that end together, and its storage lists the router's disks alone.

The sidebar holds the menu in groups that fold: the page's own is open, and the others stay as they were left in that browser. The field over it finds a page by part of its name, and Enter opens the first one found; `/` anywhere on a page starts it. At its foot are the light/dark switch and logout. The switch's Automatic follows the browser's light or dark setting; Light and Dark pin one in that browser. Below 1200 pixels the sidebar becomes a drawer behind the menu button; below 600, tables become stacked rows.

LuCI's own icons (devices, ports, signal strength) are drawn in the theme's line icons, in the accent color when up and faint when down; its realtime graphs, firewall zone colors and status colors follow the light or dark mode. The theme loads nothing from outside the router.

A fresh install shows it, and any other choice stays across upgrades: LuCI's stock theme, bootstrap, is still installed and selectable under System › System › Language and Style › Design.

The image's own pages come as LuCI's own do, one app for each software: `luci-app-orbyt` for Orbyt's own tools, `luci-app-orbyt-proxy` for the proxy, whichever backend runs it, `luci-app-einat` and `luci-app-tailscale` for the programs they are named after. Each page is in one order: its state in a sentence, kept current while the page is open, with what it can do about it beside; then the things it drives, the slots, disks, Pods or backends, each with the operations on it; then its settings. What a tool logged is folded under the state.

| Page | App | Shows and does |
|---|---|---|
| System → Boot slots | `luci-app-orbyt` | the running slot, confirmed, on trial or in the place of one that did not boot, and the last health check; the switch to the other slot; the health check's time limits |
| System → Release updates | `luci-app-orbyt` | the running system, the local repository's releases and the last sync; a sync now, an upgrade to the current release; the channel and the releases kept |
| System → Terminal | `luci-app-orbyt` | root's shell behind the web interface's login ([the terminal](#the-terminal)); the terminal followed again after a lost connection, or a new one |
| Services → Proxy | `luci-app-orbyt-proxy` | the proxy, its backend, the model's subscriptions with their nodes and last fetch, the nodes each backend leaves out, a link to the web UI of the one in use, the engine's recent messages and, apart, the backend's; a start, a stop and a restart, an update of every subscription now, the switch to the other backend; its start at boot |
| Services → Data disk | `luci-app-orbyt` | the disk, its use, its snapshots and the USB disks, one set up as the data disk or an existing one taken in; snapshots now |
| Services → Containers | `luci-app-orbyt` | each Pod, its containers and address; start, stop, restart, its logs and its declaration; the declarations played again |
| Network → Full-cone NAT | `luci-app-einat` | einat on the WAN and its public address; its interface and public port range |
| VPN → Tailscale | `luci-app-tailscale` | the node, its routes and exit node with the tailnet's approval, its peers; a login through a link or with an auth key, a logout, a disconnect and a connect; its name, advertised routes, exit node offer and acceptance of other nodes' routes |

A page asks before what cannot be undone: a switch of slot and an upgrade reboot the router, and a disk's set-up erases it, after its name is typed again; a logout asks too. A switch of the proxy's backend asks first too, naming the nodes the other backend leaves out. After a switch of slot or an upgrade the page waits for the router and loads again once it is back, or says that it did not reboot, with the tool's last messages. What the configuration push alone writes, the Pods' declarations and the proxy's model, the pages show and do not change (`docs/ops.md`). qosify's own page, Network → QoS, draws its traffic classes in the theme's colors. The pages are in Simplified Chinese when the web interface is.

## The data disk

One USB SSD, btrfs, identified by its filesystem UUID (any port, any device name). Its top level is mounted at `/mnt/data` with `nosuid,nodev,compress=zstd:3,noatime,space_cache=v2` (nothing on it runs with its owner's rights or opens a device: SMB users and the containers' volumes write there), and its subvolumes sit at fixed paths in it:

| Path | Holds |
|---|---|
| `/mnt/data/containers` | podman's storage, the Pod declarations (`pods/`) and their data |
| `/mnt/data/downloads` | downloads (the app containers') |
| `/mnt/data/shares` | the SMB share |
| `/mnt/data/logs` | the persistent system log, `messages`, rotated at 64 MiB |
| `/mnt/data/.snapshots` | read-only snapshots, `<subvolume>/<UTC time>` |

### Set one up

`orbyt-data init` erases a disk and makes it the data disk. Without an argument it lists the USB disks; with one, it asks for the device's full name again before it erases anything:

```sh
orbyt-data init             # USB disks: device, size, model, "data" if adopt takes it
orbyt-data init /dev/sda    # then type /dev/sda to confirm
orbyt-data adopt /dev/sda   # an existing data disk, taken in as it is
orbyt-data status           # the mount and the subvolumes
```

It creates the filesystem (label `orbytdata`) and the subvolumes, names the disk by UUID in the fstab entry `orbytdata`, and mounts it. The image holds that entry from its first boot, disabled and without a disk, so that the services below know from the start where their data will be. An existing data disk on a new or reset router is not initialized again: `orbyt-data adopt` names it in that entry and mounts it, and erases nothing. The Data disk page does either: Set up… on a blank disk, Take in on one that holds a data disk's filesystem. One disk is set up or taken in at a time, and none while a data disk is mounted; another asked for meanwhile, from the page or here, is refused.

### What waits for it

The container service, SMB and the persistent log start only while `/mnt/data` is mounted, and start again each time it is; until then they run nothing and write nothing. When it is unmounted, SMB stops and the containers end, as at a power cut. The proxy runs either way, its backend's state in `/mnt/data/sing-box` or `/mnt/data/honk` while the disk is mounted and in RAM otherwise: sing-box's cache (the rule-sets of the model's geosite and geoip codes, the groups' choices), or honk's geodata and its DNS and delay caches. The disk's mount and unmount restart a running backend onto the disk and off it, and leave a stopped one stopped. Without the disk, a reboot loses that state. The backend then starts without its lists, and its rules on geosite and geoip codes match nothing until they are fetched again. sing-box fetches its rule-sets as it starts, and each again a minute after a fetch that failed, as before the WAN is up. honk's daily update fetches the geodata (five minutes after the start, plus up to an hour); that update is the native API's, and runs only while the proxy's model turns the API on (`docs/ops.md`). The proxy's subscriptions are the engine's, kept on the boot disk (`/etc/orbyt-proxy-cache`) with or without the data disk. `/mnt` itself is a small filesystem in RAM (1 MiB): whatever a process writes under `/mnt/data` without the disk lands there and never on the boot disk, and a reboot forgets it. A disk plugged in after boot brings the services up without a reboot. Take it out with the router off: pulled out while in use, it loses what was not written to it yet, the containers' data included; plugged in again, it brings the services back without a reboot too.

### Snapshots

At 03:17 every day, in the router's time zone (`docs/ops.md`), cron takes a read-only snapshot of `containers` and `shares` (`orbyt-snap now`) and deletes those older than the last seven days, today's included (`orbyt-snap prune`); what they say is in the system log (`logread -e orbyt-snap`). Take one yourself at any time:

```sh
orbyt-snap now              # prints the two new snapshots
orbyt-snap list shares      # the snapshots of shares, oldest first
```

### Restore a file from a snapshot

A snapshot is a read-only copy of the subvolume as it was: copy the file back out of it. Set `file` to the file's path in the share; the commands take it from the newest snapshot (any other from `orbyt-snap list shares` works the same way):

```sh
file=photos/cat.jpg
snapshot=$(orbyt-snap list shares | tail -n 1)
cp -a "${snapshot}/${file}" "/mnt/data/shares/${file}"
```

A whole directory comes back the same way with `cp -a` of the directory.

### An enclosure that drops out

The boards' USB 3 ports run the disk with UAS. Some USB-to-SATA bridges reset under load in that mode (the kernel log shows `uas_eh_abort_handler` or `reset SuperSpeed USB device` over and over). Such an enclosure works with the older, slower mass storage protocol (BOT) instead: give `usb-storage` a quirk for its USB ID (from `/sys/bus/usb/devices/*/idVendor` and `idProduct`, e.g. `152d:0578`) with the flag `u`, which ignores UAS, and keep the file through upgrades:

```sh
echo 'options usb-storage quirks=152d:0578:u' >>/etc/modules.conf
echo /etc/modules.conf >>/etc/sysupgrade.conf
reboot
```

## Containers

podman runs app containers (qBittorrent and the like, never in the image), with crun and netavark. Their storage is on the data disk. Its bridge `podman0` is the fw4 zone `podman`: out to `wan`, in from `lan`, `wg` and `tailscale`, never to them. podman writes no firewall rules of its own (netavark's `firewall_driver = "none"`): containers leave through einat like the LAN, or masquerade when einat is off. The proxy treats their traffic as it treats the LAN's.

### Declare a Pod

Each app is a Kubernetes Pod in `/mnt/data/containers/pods/<name>.yaml`, named `<name>`. The `orbyt-containers` service plays every declaration with `podman kube play` once the data disk is mounted (at boot, or when it is plugged in), and replays one only when it has changed since; an unchanged Pod is started as it is. The images a changed declaration lacks are pulled first, while its Pod runs as it was, and one that cannot be pulled leaves that Pod running. A Pod that did not come up, as one whose image is pulled at a boot before the WAN is up, is tried again after a minute, then after two and so on, to an hour at most. A Pod whose declaration is gone is removed. Every Pod joins podman's network `podman`: 10.0.10.0/24 on `podman0`, the router 10.0.10.1, as the image's `/usr/share/orbyt-containers/networks/podman.json` sets it in place of podman's 10.88.0.0/16, so that the router's networks are all 10.0.x.0/24 (the LAN 10.0.0.0/24, WireGuard 10.0.80.0/24). More options of `podman kube play` go into `<name>.options` next to it, such as a fixed address:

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

`apply` does what the service does, once, and fails naming the Pods that did not come up. A declaration in the private repository, `pods/torrent.yaml.enc` with its `torrent.options`, comes with the push instead (`docs/ops.md`).

### Expose a port

A port reaches a container only through an fw4 port forward to its address, so give the Pod a fixed one (`--ip` above). Keep the outside port out of einat's range, 20000-29999, which einat takes for its own mappings:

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

The LAN and the VPNs' devices reach containers at their addresses directly, e.g. `http://10.0.10.20:8080/`; a tailnet device through 10.0.10.0/24 advertised as a subnet route (VPN below). The router as its exit node does not take it there: Tailscale's exit node keeps the networks of its own interfaces out of the default routes, as a guest network would, so each of them reaches the tailnet only as a route of its own.

## File sharing

ksmbd, the kernel's SMB server, shares `/mnt/data/shares` as `shares` on the LAN only: SMB 3.0 at least, a user and password always (an unknown user is refused, never a guest). While the data disk is not mounted it offers nothing and does not run. Share users are system accounts without a login, with an SMB password of their own; none is preset:

```sh
echo 'alice:x:1000:1000::/var:/bin/false' >>/etc/passwd
echo 'alice:x:1000:' >>/etc/group
ksmbd.adduser -a alice          # asks for the password
chown alice:alice /mnt/data/shares
/etc/init.d/ksmbd restart
```

More shares go under `/mnt/data/shares` in `/etc/config/ksmbd` (or LuCI's Network Shares). A change there resets the server, which ends the clients' sessions; a copy under way goes on through any other change of the router's configuration and through a LAN link lost for a moment (a patch to the package, `docs/patches.md`).

While the shares are served, the router announces them on the LAN, so that Windows lists it under Network (WS-Discovery) and Finder under Locations (mDNS and DNS-SD, `_smb._tcp`), by its host name and ksmbd's workgroup, at the LAN's IPv4 and unique local addresses, never at one of the provider's prefix. The announcer, `orbyt-discovery`, is an instance of ksmbd's service on each interface it serves, started and stopped with it (packages 0057), and runs as a user of its own without any privilege (below). A host that does not find the router connects all the same: `\\10.0.0.1\shares` on Windows, `smb://10.0.0.1/shares` on a Mac.

## VPN

Two ways in, each an fw4 zone of its own (`90-orbyt-defaults`) that forwards to `lan`, `podman` and `wan` and rejects input to the router itself but DNS (so SMB, SSH and LuCI stay LAN-only): its zone takes TCP and UDP port 53 and nothing else, and the router answers the LAN's names (`client.internal`) as it does on the LAN. A VPN's device reaches the containers at their addresses on podman's network (10.0.10.0/24), as a LAN host does; the containers open nothing towards either. The LAN reaches the devices of both in turn, for a game one side hosts for instance: a LAN host opens connections, TCP and UDP, to a WireGuard peer at its address in the tunnel and to a tailnet device at its tailnet address. Nothing is masqueraded on the way, so the device sees the host's own address and answers it through the tunnel: a WireGuard peer whose `AllowedIPs` for the router hold the LAN (10.0.0.0/24, or everything), a tailnet device that accepts the router's subnet routes (Tailscale's Linux client only with `--accept-routes`). What the device itself lets in is its own firewall's to say.

- **WireGuard** (`wg0`, in the kernel, UDP 51820, the router is 10.0.80.1/24): the image carries the interface disabled and no keys. The config push writes the private key and the peers (`network.wg0.private_key`, sections `wireguard_wg0`) and sets `network.wg0.disabled=0`. A peer asks the router's DNS at 10.0.80.1. Its traffic goes through the proxy like the LAN's and the tailnet's, split by the same rules; WireGuard's own packets carry the proxy's bypass mark (`network.wg0.fwmark`) and go direct, whatever the rules say (`docs/ops.md`). A peer that sends everything through the tunnel lists `0.0.0.0/0, ::/0` as the router's `AllowedIPs`: wg0 has no IPv6 address, so the peer's IPv6 is dropped rather than leaving beside the tunnel, outside the proxy.
- **Tailscale** (`tailscale0`, nftables mode, UDP 41641): log in once with the LAN as a subnet route; the router can also be an exit node. Its traffic goes through the proxy like the LAN's; `tailscaled`'s own connections go direct. Log in from VPN → Tailscale: through the link the page shows, or with an auth key, to Tailscale or to another control server such as Headscale; then advertise the LAN (and podman's network, 10.0.10.0/24, for the containers) and offer the exit node under the page's settings, and approve them in the tailnet's admin console. Over SSH it is:

```sh
tailscale up --advertise-routes=10.0.0.0/24,10.0.10.0/24 --advertise-exit-node --accept-dns=false
```

The page's login keeps the node's settings and leaves Tailscale's DNS off: dnsmasq answers the LAN. A tailnet device asks the router's DNS at 10.0.0.1, through the subnet route: name it in the tailnet's DNS settings as the nameserver of the domain `internal` (split DNS), and the LAN's names resolve there too. The configuration push can log in instead (`docs/ops.md`).

Tailscale marks its packets with bits of `0x00ff0000`, which `config/marks.tsv` reserves for it.

## Dynamic DNS

The WAN's addresses change with every PPPoE session, so the router keeps records at Cloudflare on them itself: ddns-scripts with its Cloudflare provider, under Services → Dynamic DNS in LuCI. The image starts with no service; the private repository's template (`uci/ddns.uci.tmpl`, `docs/ops.md`) holds two, off: `wan4`, an A record from the WAN's IPv4 address, and `wan6`, an AAAA record from its IPv6 address.

1. Create an API token at Cloudflare that may edit the zone's DNS (the "Edit zone DNS" template, for that zone alone), and put it in the secrets as `cloudflare.api_token`.
2. Create the records at Cloudflare, at any address: the router updates records, and creates none.
3. In the template, name each record (`domain` as `host@zone`, e.g. `home@example.com`, and `lookup_host` as its full name, `home.example.com`), set `enabled` to `1`, and push.

A service updates its record when the WAN comes up and when its address changes, and checks every ten minutes besides. It reads the address the record holds from Cloudflare's API, so a proxied record works too, and writes nothing while the record is current. The token is in `/etc/config/ddns`, which root alone reads, and in no command line or log (patches to ddns-scripts, `docs/patches.md`); each service's log is `/var/log/ddns/<service>.log`.

## Key exchange

The router's TLS is OpenSSL's (key-exchange): the web server and uclient-fetch through ustream-ssl, apk, curl and wget all use it, and mbedTLS, OpenWrt's default, is not in the image. Each offers and takes X25519MLKEM768 first, the hybrid of X25519 and ML-KEM-768, so that traffic recorded now cannot be read once a quantum computer breaks X25519: a browser that offers it gets it from LuCI over HTTPS, and a server that takes it gets it from the release sync, dynamic DNS and acme.sh. A peer without it still connects, over X25519. SSH takes mlkem768x25519-sha256, which OpenSSH asks for first since 10.0, and sntrup761x25519-sha512, OpenSSH 9's first choice. Signatures are not post-quantum: the certificates and the host key are what they were. tailscaled, cloudflared and honk keep TLS of their own.

## Certificates

The router can hold a publicly trusted certificate for a name of its own and serve LuCI over HTTPS with it: acme.sh under OpenWrt's ACME wrapper, under Services → ACME certificates in LuCI. It proves the name by the DNS-01 challenge at Cloudflare, a TXT record it creates and removes with the API token dynamic DNS uses, so nothing listens to the internet for it. The image starts with no certificate; the private repository's template (`uci/acme.uci.tmpl`, `docs/ops.md`) holds one, `router`, off. To turn it on:

1. The token must be allowed to edit the DNS of the name's zone (`cloudflare.api_token`, the "Edit zone DNS" template; Dynamic DNS above).
2. In the template, give the account's address (`account_email`, where Let's Encrypt writes about the account) and the certificate's name (`domains`, e.g. `router.example.com`), set `enabled` to `1`, and push. The name needs no record of its own at Cloudflare.
3. To serve LuCI with it, add two templates beside it. `uci/uhttpd.uci.tmpl` points the web server at the certificate:

   ```
   set uhttpd.main.cert='/etc/ssl/acme/router.example.com.fullchain.crt'
   set uhttpd.main.key='/etc/ssl/acme/router.example.com.key'
   ```

   and `uci/dhcp.uci.tmpl` answers the name on the LAN with the router's address, so that a browser reaches the router by the name the certificate holds:

   ```
   set dhcp.router=domain
   set dhcp.router.name='router.example.com'
   set dhcp.router.ip='10.0.0.1'
   ```

   All three may come in one push: the web server takes the certificate up when it is issued, about a minute later, and LuCI is at `https://router.example.com` from then on. `set uhttpd.main.redirect_https='1'` then sends HTTP there too.

The router checks the certificate every night and renews it when Let's Encrypt's renewal information says it is due, about two thirds into its ninety days; the web server takes the renewed one up by itself. A failed issuance is tried again at the next nightly check, or at once with `/etc/init.d/acme renew`; `logread -e acme` shows why it failed. To change a certificate's names, remove its state first (`/etc/acme/<name>_ecc`), as the wrapper renews what it has. Its key, and the account's, is ECDSA P-384 (`key_type` `ec384`, the template's and the default): acme.sh makes no new P-256 key, and a certificate issued on P-256 before gets a new P-384 key at its next renewal.

Before a certificate is there, and whenever a browser comes by another name or by the address, LuCI answers over HTTPS with a certificate the router signed itself at its first boot, as stock OpenWrt does, and over HTTP as before. The token is in `/etc/config/acme` and in acme.sh's own account file, which root alone reads, and in no command line or log (a patch to acme.sh, `docs/patches.md`).

## Cloudflare Tunnel

A Cloudflare Tunnel publishes a service of the router or the LAN under a name of your zone without opening a port: the router runs Cloudflare's connector, cloudflared, which dials Cloudflare's edge outward, and Cloudflare sends the requests for the tunnel's hostnames back through it. Which hostname goes to which service, and who may ask, is kept in Cloudflare's dashboard (a remotely managed tunnel); the router holds only the tunnel's token. It is under VPN → Cloudflare Zero Trust Tunnel in LuCI. The image starts with no tunnel; the private repository's template (`uci/cloudflared.uci.tmpl`, `docs/ops.md`) holds one, off. To turn it on:

1. In Cloudflare's Zero Trust dashboard, create a tunnel with the cloudflared connector. The dashboard shows an install command that ends in the tunnel's token, a long string that starts with `eyJ`: store that string as `cloudflare.tunnel_token` in the secrets (`sops secrets/secrets.enc.yaml`). The command itself is not run anywhere.
2. In the template, set `enabled` to `1`, and push. Within a minute the dashboard shows the tunnel healthy, with the router as its connector.
3. In the dashboard, give the tunnel its public hostnames, each with the service it goes to as the router reaches it: `http://localhost:80` for LuCI, `http://10.0.0.20:8080` for a host of the LAN. Put an Access policy before every hostname that is not meant for everyone, LuCI's above all: a hostname is on the internet the moment it is saved, and LuCI's login is then all that guards the router.

The connector starts with the router, dials again after each redial, and keeps four connections to two of Cloudflare's data centers, direct whatever the proxy's rules say (`docs/ops.md`); it takes a changed token or option at the next push. It logs to the system log (`logread -e cloudflared`, or the page's Log tab); the Tunnels tab lists the tunnels of a locally managed account, which this setup has none of. The token is in `/etc/config/cloudflared`, which root alone reads, and in the connector's environment, never on a command line or in a log (patches to the package, `docs/patches.md`). The connector runs as a user of its own, without any privilege (below).

The tests show the router's part against a stand-in that records the dial and answers nothing: the connector off until configured, started, dialing the edge its DNS names, restarted by a redial and a new token, its token kept. That a hostname reaches its service is Cloudflare's part, seen in the dashboard and with a request to the hostname.

## The terminal

The router's shell is in the web interface, under System → Terminal: a root shell for whoever is logged in to the web interface, with no login of its own. The page draws it with xterm.js; `orbyt-terminal`, a daemon of Orbyt's own, runs the shell on a pseudo-terminal behind the web server's ubus endpoint, which checks the page's session on every call, as it does for every other page. The terminal has no port of its own: it is wherever the web interface is, over the page's own scheme and certificate, and so behind whatever guards the web interface, a Cloudflare Access policy included. Anyone who can log in to the web interface gets root's shell: set root's password before anyone else is on the LAN (System → Administration).

The daemon sends a terminal's output only while its page follows it, and no more than 256 KiB ahead of what the page has drawn, so a page that stops drawing holds the shell back instead of filling the router's memory. A terminal ends when its shell exits, when its page closes it, and 30 seconds after its page stopped following it, so a page that lost its connection can follow it again (Connect again); a page loaded anew opens a new one. The router runs at most eight terminals at once. When the shell exits the page says that the terminal ended; the shell's own status is not shown, as BusyBox's login, which starts it, always ends with 0. procd restarts the daemon when it ends, which ends the terminals it ran.

## Traffic by device

The web interface shows what each LAN device has sent and received, under Services → Bandwidth Monitor: nlbwmon, which reads the kernel's connection table and counts each connection for the LAN device at its end, by address and MAC, IPv4 and IPv6, offloaded flows included.

**What the transparent proxy takes is counted with sing-box, not with honk.** sing-box gets a proxied connection through the router's connection table, so nlbwmon counts it for the device it came from, as it does a direct one. honk, the proxy's other backend, takes a connection its rules name before the connection table sees it, so nlbwmon never does: while honk runs, a device's counts are a lower bound of its traffic, right for what the router forwards itself and blind to the proxied share. The counts are a mitigation there; counting at the LAN's edge, ahead of the proxy, will replace them and is not built yet. The bytes of a proxied connection are not counted under another name either: the LAN's own subnets are the only devices (nlbwmon's package also counts every private IPv4 range, which would make a device of a WAN address in one, with the proxy's connections as its traffic).

The counts are kept in `/etc/nlbwmon`, on the boot disk's writable layer, one small compressed file for each accounting period (a month, from the 1st; the last ten are kept): written every hour and when the service stops, and carried through upgrades. A restart keeps them, a power cut loses an hour at most, and a factory reset clears them. The data disk is not needed.

To count another network of the router's (a guest network, a VPN's), add its logical interface or its subnet to the list, in a template of the private repository, `uci/nlbwmon.uci.tmpl` (`docs/ops.md`):

```
del_list nlbwmon.@nlbwmon[0].local_network='guest'
add_list nlbwmon.@nlbwmon[0].local_network='guest'
```

The daemon is restarted when it ends (a patch to the package's init script, `docs/patches.md`) and goes on from the counts it wrote down at its last refresh, half a minute before at most. It is stopped at a shutdown while its directory can still be written (a second patch): without that a reboot would lose what was counted since the last hourly write.

## Full-cone NAT

einat translates the LAN's IPv4 TCP, UDP and ICMP on the WAN's device, `pppoe-wan` (Network → Full-cone NAT in LuCI): a host that has sent from a port is reached at the public port einat gave it, by anyone. The firewall's masquerade translates the rest: other protocols, and whatever leaves by another device of the zone `wan`. So a WAN on DHCP works as soon as it is configured, with masquerade alone; for full-cone NAT there too, set einat's WAN device to the one the WAN uses.

While einat runs, its wrapper (`/usr/libexec/einat-start`) keeps a table of its own, `ip einat`, which takes what leaves by einat's device past the masquerade. The table goes with einat however einat ends, so the LAN keeps its way out, and procd starts einat again 5 s later, as often as it takes. einat ends when it cannot attach to a device that is there (a patch, `docs/patches.md`), and waits for one that is not.

## Port mapping

A LAN host can ask the router for a public port: a game console that wants an open NAT, a file-sharing client that announces the port it listens on. miniupnpd answers by UPnP IGD, NAT-PMP and PCP, under Services → UPnP IGD & PCP in LuCI. It is off until you turn it on there (or with `set upnpd.config.enabled='1'` in a template of the private repository, `uci/upnpd.uci.tmpl`): once on, every host of the LAN can open ports to itself, which is what the protocols are for, so turn it on for a LAN whose hosts you trust with that.

The NAT itself is full cone without it, for a host that has sent from a port. Port mapping adds the port a host names before it has sent anything.

- A host maps to its own address alone, to its ports from 1024 up, and gets a public port from 1024 up outside einat's range (20000 to 29999, `einat.config.ports`): inside that range a packet from the internet meets einat first, which knows nothing of the mapping. The rules are written at the first boot from einat's range as it is then; change them with the range (the page's ACL section).
- A host of the LAN's IPv6 prefix asks by PCP for a port of its own address, from 1024 up as over IPv4, to be let in through the firewall; nothing is translated. A lower port is refused (a patch to miniupnpd, which checked none over IPv6).
- A mapping lasts as long as its lease, through firewall reloads and at the WAN's new address after a redial, and is gone with a restart of the router; hosts renew.
- The router must have a public WAN address: with a private one, behind another router's NAT, the daemon gives no mapping, and one would open nothing upstream.

The daemon is restarted when it ends and after every firewall reload, which empties its chains (patches to the package, `docs/patches.md`).

## Metrics

The node exporter (prometheus-node-exporter-ucode) answers on the LAN only, at `http://10.0.0.1:9101/metrics`: CPU, memory, network interfaces, filesystems (the boot disk's, and the data disk's while mounted) and temperatures (the SoC's, through `rockchip-thermal` and hwmon). It needs no data disk.

## What the daemons may do

The daemons that face the network run with the privileges they need alone, which procd's jail (ujail, without namespaces) gives them: a capability set in `/etc/capabilities/<name>.json`, bounding, effective and permitted alike (and ambient for sing-box, whose wrapper hands them to it), and `no_new_privs`, so that no program they run gains more (service-privileges, sing-box-backend).

| Daemon | User | Capabilities |
|---|---|---|
| honk | root | `CAP_BPF`, `CAP_PERFMON`, `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE`, `CAP_SYS_ADMIN` |
| sing-box | `sing-box` | `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE`, `CAP_SYS_PTRACE`, `CAP_DAC_READ_SEARCH` (a rule's process name, from `/proc`) |
| tailscaled | root | `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE` |
| cloudflared | `cloudflared` | none |
| orbyt-discovery | `orbyt-discovery` | none |

`grep -E '^(Uid|Cap|NoNewPrivs)' /proc/$(pidof honk-core)/status` shows what one holds; procd's process id for the service is the jail's, whose child is the daemon. Tailscale SSH, which needs the capabilities to switch users, is not set up; turning it on means adding `CAP_SETUID` and `CAP_SETGID` to tailscaled's set. A locally managed tunnel keeps its files in `/etc/cloudflared`, which the connector's group reads.
