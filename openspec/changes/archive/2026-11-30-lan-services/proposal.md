# Proposal

## Why

The router forwards every LAN device's traffic and cannot say which device used how much of it: the node exporter counts interfaces, not devices. And its shell is reached over SSH alone, which a phone or a borrowed computer on the LAN may not have at hand when the web interface is all that is open. OpenWrt's feeds hold a program for each, nlbwmon and ttyd, with LuCI's pages. As packaged, nlbwmon keeps its counts in memory, where a restart ends them, and counts every address of the private ranges as a device; ttyd's page in LuCI is a frame over plain HTTP, which a browser may refuse to show in a web interface opened over HTTPS, as the image's is once it has a certificate (acme-certificates). Neither is restarted when it ends.

## What Changes

- **Each LAN device's traffic counted, as far as nlbwmon sees it**: nlbwmon and LuCI's page for it (luci-app-nlbwmon), counting the devices of the LAN's own subnets, IPv4 and IPv6, over the connections the router forwards itself: offloaded by the flowtable and translated by einat. Seen on the emulator: those are counted right, and a connection honk's transparent proxy takes is not counted at all, as honk takes it before the connection table nlbwmon reads sees it. The maintainer's decision (2026-11-29): ship nlbwmon with that limit stated, as a mitigation. A device's counts are a lower bound while the proxy runs, and counting at the LAN's edge, ahead of the proxy, is a later change of its own.
- **The counts kept**: the database on the boot disk's writable layer instead of memory, committed hourly, some tens of kilobytes at a time, and on the upgrade's list of kept files: a restart, a power cut and an upgrade keep the month's counts; a factory reset clears them.
- **A terminal in the web interface**: ttyd and LuCI's page for it (luci-app-ttyd), on the LAN alone, behind the system's own login, as SSH is, over plain HTTP as the package has it. LuCI's page shows the instance that matches how the web interface itself was opened, and where a page opened over HTTPS has only a plain terminal, which a browser will not load into it, the page says so and links to it (a patch to the page, meant for upstream). An operator with a certificate gives the terminal a TLS instance beside the web server's (the lines are in the documentation).
- **The terminal there after the LAN was set up anew** (a patch to ttyd's init script, its premise seen on the emulator): ttyd binds to the LAN's device, which netifd makes anew when the interface restarts; the terminal then refuses every connection until ttyd is restarted. The instance follows its interface.
- **The terminal with a new certificate** (a patch to ttyd's init script, its premise seen): an issued or renewed certificate is served by a TLS instance as by the web interface, without a restart by hand.
- **Both restarted when they end** (a patch to each init script, premises to be seen first): the packages' init scripts ask procd for no respawn, and a daemon that ends stays down until the router restarts.
- **Tests**: a LAN device's download and upload counted, over IPv4 and IPv6, with the proxy running; a download through the proxy counted for no one; the counts after a restart and on the upgrade's list; the terminal on the LAN and refused from the internet, its login, both its schemes and a replaced certificate; each daemon back after it was killed.

## Capabilities

### New Capabilities
- `services/traffic-accounting`: each LAN device's traffic counted over the connections the router forwards itself, what the proxy takes left uncounted and attributed to no one (a mitigation), the counts kept through restarts and upgrades, accounting resumed after its daemon ends, and the counts in the web interface.
- `services/web-terminal`: a terminal for the router's shell in the web interface: on the LAN alone, behind the system's login, over the scheme the web interface was opened with and with its certificate, restarted when it ends.

### Modified Capabilities

None.

## Impact

- `config/services.seed`: nlbwmon, luci-app-nlbwmon, ttyd, luci-app-ttyd (ttyd brings libwebsockets, libuv and libcap); their Simplified Chinese strings follow LuCI's language setting.
- `files/etc/uci-defaults/` and `files/lib/upgrade/keep.d/`: the accounting's first-boot defaults (the database's directory and commit interval, the LAN as the counted network) and what an upgrade keeps (the database, the defaults' marker).
- `patches/packages/`: a respawn in nlbwmon's and ttyd's init scripts, ttyd following its interface's device and restarting on a changed certificate; `patches/luci/`: the terminal page choosing its instance by the page's scheme; each written up in `docs/patches.md`. The register of reviewed warnings for what the new packages bring (`tests/reviewed-warnings.toml`).
- Tests: `tests/services/test_traffic_accounting.py` and `tests/services/test_web_terminal.py`, a WebSocket client among the sandbox's probes for the terminal's session.
- `docs/services.md`: what is counted, what is not and why that is a mitigation, where the counts are kept, the terminal and its login, and the lines that give it a TLS instance with the ACME certificate beside the web server's.
- CI: the seed's new packages move the host-toolchain key again, within the stack's one release verification; the change itself is verified locally.
