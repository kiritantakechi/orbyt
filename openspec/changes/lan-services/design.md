# Design

## Context

- nlbwmon (jow-/nlbwmon of 2025-06-02, the packages feed's release 2) reads the kernel's connection tracking over netlink and counts, for each connection with an end in one of its local subnets, bytes and packets by that end's address, its MAC, the address family and the protocol. It keeps a database in memory, refreshes the counters of established connections every `refresh_interval` (30 s), and writes the database to `database_directory` every `commit_interval` (24 h); its client, `nlbw`, asks the daemon over a UNIX socket. The package's directory is `/var/lib/nlbwmon`, in memory. Its local networks are the three private IPv4 ranges and `lan`, a logical interface whose subnets the init script resolves when it starts the daemon and gives as `-s` arguments.
- nlbwmon's init script starts one procd instance at nice 19, with no respawn. It reloads on a change of its configuration, of `dhcp` or of `system`, on events of the interfaces that have a DHCP section, and, through a hotplug script, on every interface coming up.
- luci-app-nlbwmon has three pages under Services: the counts by host, by protocol and by address family, the configuration, and a backup of the database. They read through `/usr/libexec/nlbwmon-action`, which runs `nlbw`.
- The image forwards with software flow offloading (`91-orbyt-datapath`), and fw4's flowtable has a `counter` statement, with which the kernel adds an offloaded flow's packets to its connection's counters. einat translates at the WAN's tc hooks, outside netfilter; honk's transparent proxy takes the connections its rules name (TPROXY for TCP, a queue for UDP) and opens its own from the router.
- ttyd 1.7.7 serves a terminal to browsers over HTTP and a WebSocket, with libwebsockets. The package's configuration is one instance: the program `/bin/login` on the device of `@lan`, port 7681 by default, plain HTTP. An instance may serve TLS (`ssl`, `ssl_cert`, `ssl_key`); ttyd reads the pair when it starts. The init script starts a procd instance for each `ttyd` section, with no respawn, and reloads on a change of its configuration alone; a `credential` would go on the command line, and the image sets none.
- `/bin/login` is BusyBox's. The image has no preset root password (firmware/base-system): until the administrator sets one, SSH and the web interface let root in without one.
- luci-app-ttyd has two pages under Services: the terminal, a frame whose address is `http` or `https`, by the first instance's `ssl`, the page's host name and that instance's port; and the instances' configuration, which adds and removes instances.
- uhttpd serves the web interface on ports 80 and 443 of every address, 443 with the pair `uhttpd.main.cert` and `uhttpd.main.key`: a certificate the router signs itself at its first boot, or the ACME certificate an operator's push points it at, with or without `redirect_https` (acme-certificates, `docs/services.md`). uhttpd's init script reloads on the ACME wrapper's `acme.issue` and `acme.renew` events and restarts the server when the pair's files changed.
- An upgrade starts the new slot with a fresh writable layer that holds the migrated configuration: the packages' configuration files and what `/lib/upgrade/keep.d` lists. The image's own first-boot defaults are in `files/etc/uci-defaults`, each batch behind a marker file that keep.d carries through upgrades (`92-orbyt-services`).
- The data disk holds the write-heavy workloads and the persistent logs; routing's own services work without it (storage/data-disk, services/monitoring).
- CI runs once, on the final head of a stack, as its release verification; a change is verified locally until then (2026-11-19).

## Goals / Non-Goals

**Goals:**
- A LAN device's counts right on each path this image forwards by, kept through restarts and upgrades, with or without the data disk.
- A terminal that works in the web interface however that was opened, behind the gate SSH has, on the LAN alone.
- Both daemons there for as long as the router runs.

**Non-Goals:**
- Counts for VPN peers and containers: the counted networks are a list in nlbwmon's configuration, which an operator extends.
- Limits or shaping by device (network/qos), and the counts among the exported metrics (services/monitoring).
- The terminal from outside the LAN: a tunnel's hostname with Access in front of it is the operator's to set up (services/cloudflare-tunnel).
- A terminal user other than the system's, or ttyd's own basic authentication (`credential`, which the init script would put on a command line).
- A browser's trust in the certificate the router signed itself.

## Decisions

### D1: The feeds' packages

nlbwmon, luci-app-nlbwmon, ttyd and luci-app-ttyd are selected in `config/services.seed`. Task 2.1 records what they add to the image and to the build's warnings report; the C programs among them, and ttyd's libraries, get the warnings' review of every package in the image (task 3.9).

### D2: The LAN's subnets are what is counted

The image's configuration names `lan` alone as nlbwmon's local network, in place of the private ranges with it. With the ranges, an address counts as a device wherever it is: the router's own WAN address behind an upstream router with a private subnet, whose entry would then hold the router's own traffic, the proxy's connections among it, beside the devices' own. A name follows the LAN's actual subnets, its delegated IPv6 prefix among them.

Premise (task 2.2): on the emulated R4S, with the package's configuration, what a LAN client's download of known size is counted as, over IPv4 and IPv6, offloaded, and through the proxy; and which entries the router's own traffic makes. A path whose bytes are not counted, or counted twice, is brought back with what was seen before a fix is chosen: the requirement is that each path counts. Premise (task 2.4): after a redial that brings another IPv6 prefix, whether the daemon's subnets are the new prefix's; if they stay the old one's, the cause gets its own decision.

### D3: The database on the writable layer, committed hourly

`database_directory` is `/etc/nlbwmon` and `commit_interval` `1h`, and `/lib/upgrade/keep.d` lists the directory. Accounting belongs to routing and must not wait for the data disk; what it writes is small (task 2.3 measures a commit), far from the workloads the data disk is for, and an hour bounds what a power cut loses.

Premise (task 2.3): that the daemon commits when procd stops it, so that a restart of the router loses nothing; the size of a period's file; and that the upgrade's list holds the directory's files.

Alternative considered: the data disk's `logs` subvolume. The counts would then start late, stop with the disk, and need the mount's trigger, for a file of some kilobytes.

### D4: Both daemons respawned

nlbwmon's and ttyd's init scripts ask procd for a respawn, with procd's defaults: neither ends by design while it is configured, so an end is a fault, and procd's limit of crashes within an hour is right for a fault that repeats at once. Two patches to `patches/packages/`, `Upstream-Status: Pending`.

Premise (task 2.5): each daemon killed stays down. If procd starts either again as it is, its patch goes.

### D5: The terminal on the LAN, behind the system's login

The package's instance stays as it is: `/bin/login` on the LAN's device. Its gate is SSH's: root's password once one is set, none before. The firewall's `wan` zone rejects the port as it rejects every other, and the instance listens on the LAN's addresses alone.

Premise (task 2.6): on a fresh image the instance listens after the boot, on which addresses, and again after the LAN's interface was restarted; the WAN's side is refused; a session reaches root's shell. An instance that is not there after a boot or after the LAN's restart gets its own decision with the cause seen.

### D6: Two instances, and the page follows its scheme

A second instance, `ttyd.tls`, serves TLS on port 7682 with the web server's pair, `/etc/uhttpd.crt` and `/etc/uhttpd.key` on a fresh configuration. luci-app-ttyd's terminal page shows, among the enabled instances, the first whose `ssl` matches the page's own scheme, and falls back to the first as today (`patches/luci/`, `Upstream-Status: Pending`): the instances are already a list in the app's configuration page, and only the terminal page knows one alone.

A web interface opened over HTTP then shows the plain instance, as the stock page does. One opened over HTTPS shows the TLS instance, whose certificate is the one the browser already accepted for the page's host. An operator who points uhttpd at an ACME certificate gives the terminal the same two paths in the same template (`docs/services.md`).

Premise (task 2.7), in a browser on the emulated router: the stock page in a web interface opened over HTTPS shows no terminal (a frame over plain HTTP is mixed content), and a frame over TLS on another port with the same certificate is shown once the page's own certificate was accepted. If the stock page works under HTTPS, the second instance and the patch go.

Alternatives considered: one instance that an operator switches to TLS with the ACME certificate (the fresh image's HTTPS, and afterwards the web interface by address over HTTP, would show no terminal); one port for both schemes (libwebsockets can accept plain HTTP on a TLS port, but ttyd has no option for it, and it would take a change to the program).

### D7: The terminal restarts on a changed certificate

ttyd's init script names an instance's certificate and key as the instance's files and reloads on `acme.issue` and `acme.renew`, as uhttpd's does: procd restarts the instance whose pair changed (`patches/packages/`, `Upstream-Status: Pending`).

Premise (task 2.8): a TLS instance goes on serving the certificate it started with after the files were replaced and the event sent. If ttyd or the script takes the new pair up as it is, the patch goes.

### D8: First-boot defaults behind their own marker

`files/etc/uci-defaults/95-orbyt-lan-services` sets D2's, D3's and D6's configuration on a fresh configuration, behind the marker `/etc/orbyt-lan-services`, which keep.d carries through upgrades with the database's directory: an operator's later changes, a removed instance among them, stay. It is its own batch, as dynamic DNS's and the certificates' are: an upgrade that brings the packages carries the earlier batches' markers over.

### D9: Tests

`tests/services/test_traffic_accounting.py`: a LAN client's download and upload of known size against the emulated internet's web server, over IPv4, over IPv6 and through a connection the proxy takes, each read from the daemon's counts once it has refreshed them; the counts after a restart of the router, and on the upgrade's list; the daemon killed; the pages and `nlbwmon-action`'s data.

`tests/services/test_web_terminal.py`: the terminal's page and a session from a LAN client, refused from the internet's side; root's shell after the login, and no shell after a wrong password once root has one (set and removed by the test); the TLS port's certificate against the web interface's; the page's choice of instance (the view's source on the image, and in a browser on the emulated router); a replaced pair served after the event; the server killed; the LAN's interface restarted. A session is a WebSocket: the sandbox's probe gets a small client for it, from the standard library.

Both modules restore what they change, as the services' other modules do. The R4S runs the services and ops suites; the R6S the two modules and the register's tests.
