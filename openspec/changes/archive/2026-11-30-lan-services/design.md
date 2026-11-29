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
- A LAN device's counts right for every connection the router forwards itself, kept through restarts and upgrades, with or without the data disk; what the accounting cannot see said plainly, and counted for no one else.
- A terminal that works in the web interface however that was opened, behind the gate SSH has, on the LAN alone.
- Both daemons there for as long as the router runs.

**Non-Goals:**
- Counts of the connections the transparent proxy takes: nlbwmon cannot see them (D2). Counting at the LAN's edge, ahead of the proxy, is a component of our own and a later change; what ships here is a mitigation until then.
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

Seen (task 2.2): downloads and an upload over IPv4 and IPv6 are counted for the device, the payload and some 2 % of headers, offloaded or not. A connection the proxy takes is counted nowhere: honk's LAN programs redirect it into honk's own namespace before netfilter sees a packet of it, and that namespace tracks no connections. nlbwmon counts from the connection table and cannot see it. The requirement that every path counts does not hold with nlbwmon as it is. Task 2.4's premise holds: the daemon restarts with the LAN's new subnets.

Decided (the maintainer, 2026-11-29): nlbwmon ships, and what it does is a mitigation. The capability requires the connections the router forwards itself counted right, with the proxy running, and states the rest as a limit: a connection the proxy takes is counted for no one, the device's counts are a lower bound while the proxy runs, and the documentation says so where it describes the counts. Naming `lan` alone is what keeps the limit an omission and not an error: with the package's private ranges, a WAN address in one of them would be a device whose traffic is the proxy's connections, every proxied device's bytes under one wrong name. LuCI's page cannot say any of this; a note there would be a patch about this image's proxy, which upstream has no use for.

What ends the mitigation is counting at the LAN's edge, where a device's packets pass before the proxy's programs take them: a component of our own (the proxy's own programs already see every such packet), accurate on every path, and a change of its own. It is not proposed here.

Alternatives considered: leaving the accounting out until that component exists (no counts at all meanwhile, for a limit that touches only the proxied share); reading the proxy's API for the rest (it lists live connections alone, with no totals by device, and two sources would have to be merged in a page of ours).

### D3: The database on the writable layer, committed hourly

`database_directory` is `/etc/nlbwmon` and `commit_interval` `1h`, and `/lib/upgrade/keep.d` lists the directory. Accounting belongs to routing and must not wait for the data disk; what it writes is small (task 2.3 measures a commit), far from the workloads the data disk is for, and an hour bounds what a power cut loses.

Premise (task 2.3): that the daemon commits when procd stops it, so that a restart of the router loses nothing; the size of a period's file; and that the upgrade's list holds the directory's files.

Seen (task 2.3): a restart of the service writes the database, and the upgrade's list holds a kept directory's files. Seen later, by the capability's own test (2026-11-29): a restart of the router does not. The init script has no `STOP`; at a shutdown the daemon runs on until procd's SIGTERM to every process, which comes after the shutdown scripts have remounted the filesystems read-only, and its last write fails ("Read-only file system", from a probe service at that point). The counts since the last commit were gone after a reboot. The premise had been taken from the service's restart alone; it falls for the router's, and the script gets a `STOP` ahead of the unmount (`patches/packages/`, `Upstream-Status: Pending`).

Alternative considered: the data disk's `logs` subvolume. The counts would then start late, stop with the disk, and need the mount's trigger, for a file of some kilobytes.

### D4: Both daemons respawned

nlbwmon's and ttyd's init scripts ask procd for a respawn, with procd's defaults: neither ends by design while it is configured, so an end is a fault, and procd's limit of crashes within an hour is right for a fault that repeats at once. Two patches to `patches/packages/`, `Upstream-Status: Pending`.

Premise (task 2.5): each daemon killed stays down. If procd starts either again as it is, its patch goes.

Seen (task 2.5): each daemon killed stays down. Both patches stay. A respawned nlbwmon goes on from the counts of its last refresh: by its source it writes them to `/tmp` every `refresh_interval` and reads them from there when it starts, and the capability's test holds it to that.

### D5: The terminal on the LAN, behind the system's login

The package's instance stays as it is: `/bin/login` on the LAN's device. Its gate is SSH's: root's password once one is set, none before. The firewall's `wan` zone rejects the port as it rejects every other, and the instance listens on the LAN's addresses alone.

Premise (task 2.6): on a fresh image the instance listens after the boot, on which addresses, and again after the LAN's interface was restarted; the WAN's side is refused; a session reaches root's shell. An instance that is not there after a boot or after the LAN's restart gets its own decision with the cause seen.

Seen (task 2.6): the instance listens on the LAN's IPv4 address alone, the WAN's side is refused, and a session reaches root's shell behind BusyBox's login, with root's password once one is set. After the LAN's interface was restarted the instance was still there and refused every connection (D6).

### D6: An instance follows the interface it is bound to

netifd makes the LAN's bridge anew when the interface goes down and up. ttyd binds its socket to the device it was started with, and a socket bound to a device that is gone accepts nothing: the terminal is deaf from then on, though its process runs and its port is listed (task 2.6). And an instance whose `@interface` has no device when the script runs is started with no `-i` at all, on every address.

ttyd's init script names the device of an `@interface` instance as the instance's `netdev` and reloads when that interface comes up: procd restarts an instance whose device has another index. An instance whose interface has no device is not started until it has one (`patches/packages/`, `Upstream-Status: Pending`).

### D7: The page follows its scheme, and says what it cannot show

luci-app-ttyd's terminal page shows, among the enabled instances, the first whose `ssl` matches the scheme the page itself was opened with. Where none does, a page opened over HTTP shows a TLS instance, which a frame may load, and a page opened over HTTPS says that a terminal served over plain HTTP cannot be shown in it and links to that terminal in a tab of its own (`patches/luci/`, `Upstream-Status: Pending`, with the two strings in the template and the Simplified Chinese catalogue). The instances are already a list in the app's configuration page; only the terminal page knows the first alone.

The image keeps the package's one instance, over plain HTTP. A TLS instance is the operator's, with the certificate the web server got: the lines are in `docs/services.md`, beside the web server's own. The first plan, a TLS instance from the first boot with the pair the web server signs itself, fell with its premise (task 2.7): that pair's certificate is DER, which ttyd does not read, and a converted copy would be a second certificate to keep in step.

Seen (task 2.7): over HTTP the stock page shows the terminal. That a frame over plain HTTP is blocked in a page loaded over HTTPS is the web platform's rule (Mixed Content), which the browser at hand could not be made to show: it opens no page whose certificate the Mac does not trust, and exempts the loopback address the emulated router is reached by.

Alternatives considered: one port for both schemes (libwebsockets can accept plain HTTP on a TLS port, but ttyd has no option for it, and it would take a change to the program); uhttpd signing its own pair as PEM (the pairs of installed routers stay DER through upgrades).

### D8: The terminal restarts on a changed certificate

ttyd's init script names an instance's certificate and key as the instance's files and reloads on `acme.issue` and `acme.renew`, as uhttpd's does: procd restarts the instance whose pair changed (`patches/packages/`, `Upstream-Status: Pending`).

Premise (task 2.8): a TLS instance goes on serving the certificate it started with after the files were replaced and the event sent. If ttyd or the script takes the new pair up as it is, the patch goes.

Seen (task 2.8): after the pair's files were replaced and `acme.renew` sent, the web server served the new certificate and the terminal the old one. The patch stays.

### D9: First-boot defaults behind their own marker

The accounting's configuration (D2, D3) is set on a fresh configuration by `files/etc/uci-defaults/95-orbyt-lan-services`, behind the marker `/etc/orbyt-lan-services`, which keep.d carries through upgrades with the database's directory: an operator's later changes stay. It is its own batch, as dynamic DNS's and the certificates' are: an upgrade that brings the packages carries the earlier batches' markers over. The terminal needs none: the package's instance is the image's (D7).

### D10: Tests

`tests/services/test_traffic_accounting.py`, with the proxy running throughout: a LAN client's download and upload of a set size against the emulated internet's iperf3 server, over IPv4 and IPv6, each read from the counts LuCI's page reads (`nlbwmon-action`) once the daemon has them; a download through a connection the proxy takes, one connection of the sandbox's own probe (honk keeps a tunnel ready to a destination two connections went to, as an iperf3 test's two do, and iperf3's server, which serves one client at a time, takes that silent tunnel for its next client and resets whoever queued behind it), after which no entry has grown by its size and the counted subnets are the LAN's alone (the stated limit, held to what the documentation says: a count that holds the transfer fails the test, and ends the mitigation's wording with it); the counts after a restart of the router, and on the upgrade's list; the daemon killed; the pages and their data.

`tests/services/test_web_terminal.py`: the terminal's page and a session from a LAN client, refused from the internet's side; root's shell after the login, and no shell after a wrong password once root has one (set and removed by the test); a TLS instance given the web server's pair, a PEM pair the test makes, its certificate against the web interface's, and the replaced pair served after the event; the page's choice of instance (the view's source on the image, and in a browser on the emulated router); the server killed; the LAN's interface restarted. A session is a WebSocket: the sandbox's probe gets a small client for it, from the standard library.

Both modules restore what they change, as the services' other modules do. The R4S runs the services and ops suites; the R6S the two modules and the register's tests.

## Open Questions

None. The proxy's path (D2, task 2.2) was the maintainer's decision, asked and answered 2026-11-29: nlbwmon ships with the limit stated, as a mitigation.
