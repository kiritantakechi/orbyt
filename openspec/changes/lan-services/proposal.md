# Proposal

## Why

The router forwards every LAN device's traffic and cannot say which device used how much of it: the node exporter counts interfaces, not devices. And its shell is reached over SSH alone, which a phone or a borrowed computer on the LAN may not have at hand when the web interface is all that is open. OpenWrt's feeds hold a program for each, nlbwmon and ttyd, with LuCI's pages. As packaged, nlbwmon keeps its counts in memory, where a restart ends them, and counts every address of the private ranges as a device; ttyd's page in LuCI is a frame over plain HTTP, which a browser may refuse to show in a web interface opened over HTTPS, as the image's is once it has a certificate (acme-certificates). Neither is restarted when it ends.

## What Changes

- **Each LAN device's traffic counted**: nlbwmon and LuCI's page for it (luci-app-nlbwmon), counting the devices of the LAN's own subnets, IPv4 and IPv6, on this image's forwarding path: software flow offloading, einat's NAT, and honk's transparent proxy (premise to be seen on the emulator first: that a device's counts match what it sent and received on each of these paths).
- **The counts kept**: the database on the boot disk's writable layer instead of memory, committed hourly, some tens of kilobytes at a time, and on the upgrade's list of kept files: a restart, a power cut and an upgrade keep the month's counts; a factory reset clears them.
- **A terminal in the web interface**: ttyd and LuCI's page for it (luci-app-ttyd), on the LAN alone, behind the system's own login, as SSH is. One instance over plain HTTP and one over TLS with the web server's certificate, and LuCI's page showing the one that matches how the web interface itself was opened (a patch to the page, meant for upstream; premise to be seen in a browser first: that the stock page stays empty in a web interface opened over HTTPS).
- **The terminal with the web server's new certificate** (a patch to ttyd's init script, premise to be seen first): an issued or renewed certificate is served by the terminal as by the web interface, without a restart by hand.
- **Both restarted when they end** (a patch to each init script, premises to be seen first): the packages' init scripts ask procd for no respawn, and a daemon that ends stays down until the router restarts.
- **Tests**: a LAN device's download and upload counted, over IPv4 and IPv6 and through the proxy; the counts after a restart and on the upgrade's list; the terminal on the LAN and refused from the internet, its login, both its schemes and a replaced certificate; each daemon back after it was killed.

## Capabilities

### New Capabilities
- `services/traffic-accounting`: each LAN device's traffic counted on the router's forwarding paths, the counts kept through restarts and upgrades, accounting resumed after its daemon ends, and the counts in the web interface.
- `services/web-terminal`: a terminal for the router's shell in the web interface: on the LAN alone, behind the system's login, over the scheme the web interface was opened with and with its certificate, restarted when it ends.

### Modified Capabilities

None.

## Impact

- `config/services.seed`: nlbwmon, luci-app-nlbwmon, ttyd, luci-app-ttyd (ttyd brings libwebsockets, libuv and libcap); their Simplified Chinese strings follow LuCI's language setting.
- `files/etc/uci-defaults/` and `files/lib/upgrade/keep.d/`: the two services' first-boot defaults (the database's directory and commit interval, the LAN as the counted network, the terminal's TLS instance) and what an upgrade keeps (the database, the defaults' marker).
- `patches/packages/`: a respawn in nlbwmon's and ttyd's init scripts, ttyd's restart on a changed certificate; `patches/luci/`: the terminal page choosing its instance by the page's scheme; each only if its premise holds, each written up in `docs/patches.md`. The register of reviewed warnings for what the new packages bring (`tests/reviewed-warnings.toml`).
- Tests: `tests/services/test_traffic_accounting.py` and `tests/services/test_web_terminal.py`, a WebSocket client among the sandbox's probes for the terminal's session.
- `docs/services.md`: what is counted and where it is kept, the terminal and its two schemes, and the lines that give the terminal the ACME certificate beside the web server's.
- CI: the seed's new packages move the host-toolchain key again, within the stack's one release verification; the change itself is verified locally.
