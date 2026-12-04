# Proposal

## Why

The web interface reaches only half of what the image runs. The services from OpenWrt's feeds came with LuCI's pages (dynamic DNS, certificates, the tunnel, file sharing, the terminal, traffic by device, port mapping), and honk brought its own. Orbyt's own tools have none: the A/B slots and the health check (orbyt-ab), the local repository of releases and the upgrade from it (orbyt-sync), the data disk and its snapshots (orbyt-data), the Pods (orbyt-containers), and the full-cone NAT (einat) are reached over SSH alone, by commands the administrator has to know. Of the feeds' packages, qosify and Tailscale run without a page either. The maintainer asked on 2026-12-02 for pages for every one of them, alike and orderly, and chose to have QoS and Tailscale in the same change. Later that day they asked for Tailscale's page to do what the command does, not only show it, and for the pages' code and names to be made one, orderly and alike.

## What Changes

- **A page for each of Orbyt's own tools**, in one package of the image's feed, `luci-app-orbyt-pages`: System → Boot slots (the slot, the trial, the last health check, the manual switch, the check's time limits), System → Release updates (the running system, the local releases, a sync and an upgrade from the page, the channel and how many to keep), Services → Data disk (the disk and its use, the snapshots and one taken now, a USB disk set up as the data disk or an existing one taken in), Services → Containers (the Pods and their containers, started, stopped and restarted, their logs and declarations), Network → Full-cone NAT (einat's state on the WAN and its settings).
- **Tailscale**, under VPN → Tailscale, from the same package: the node, its addresses, its routes and exit node with the tailnet's approval, its peers and how each is reached; a login through a link or with an auth key, to Tailscale's control server or another such as Headscale; a logout; a disconnect and a connect; the node's name, the routes it advertises, its exit node offer and whether it takes other nodes' routes. A login keeps the settings; the configuration push's own login, run when its key or options change, sets them anew (`docs/ops.md`). The feeds' own page for Tailscale (luci-app-tailscale-community) is not taken: its init script rewrites the firewall and dnsmasq, which the image owns.
- **QoS under Network**: the feeds' page for qosify (luci-app-qosify), checked against the image's qosify (its configuration's defaults and the patches to the daemon and its status), and its traffic classes drawn in the theme's palette: as packaged they take the theme's action and success colors, which in Orbyt's theme are one emerald, so two classes would look the same.
- **One way to look and work**: every page of the package shows its state first, then what can be done, then its settings, in LuCI's own widgets alone (no stylesheet of its own), so that every theme draws them as it draws LuCI's pages; every string in Simplified Chinese; the router reached through one backend of fixed operations, granted to a logged-in administrator alone; an operation that reboots, upgrades or erases asks first, and an erase only once the disk's name is typed again, as the command asks. What the configuration push alone writes, the Pods' declarations, the pages show and do not change. One naming throughout: a page's view, menu entry and reading operation share its name, and each acting operation is named after its page and the command it runs.
- **Tests**: each page's operations called as the page calls them, with a logged-in session, and their effect on the router; without a session, refused; the strings against the catalogue; the pages' files without a stylesheet. How they look, light and dark and at phone width, in a browser.

## Capabilities

### New Capabilities
- `firmware/web-pages`: the image's own pages in the web interface: one order of state, operations and settings in LuCI's widgets alone, Simplified Chinese for every string, a backend of fixed operations for a logged-in administrator alone, and confirmation before an operation that cannot be undone.

### Modified Capabilities
- `firmware/ab-upgrade`: the slots in the web interface: what the status command shows, and the manual switch from the page.
- `release/device-sync`: the releases in the web interface: the local repository, a sync and an upgrade from the page, and the sync's settings.
- `storage/data-disk`: the data disk in the web interface: its state and use, the snapshots and a manual one, a disk set up or taken in from the page.
- `services/containers`: the Pods in the web interface: their state, started, stopped and restarted from the page, their logs, and their declarations shown and not changed.
- `network/nat`: the NAT in the web interface: einat's state on the WAN and its settings.
- `network/qos`: QoS in the web interface, its traffic classes in colors told apart in light and dark.
- `services/vpn`: Tailscale's state in the web interface, and Tailscale from it: a login and a logout, a disconnect and a connect, and its settings.

## Impact

- `feed/luci/luci-app-orbyt-pages`: the package: the views and their shared module, the menu, the ACL, the rpcd backend (ucode), the Simplified Chinese catalogue.
- `feed/luci/luci-theme-orbyt`: qosify's class colors from the theme's palette, light and dark (`cascade.css`).
- `config/services.seed` and `config/datapath.seed`: `luci-app-orbyt-pages` and `luci-app-qosify`.
- Tests: the pages' scenarios in the modules of their capabilities (`tests/firmware/test_ab_upgrade.py`, `tests/release/test_device_sync.py`, `tests/storage/test_data_disk.py`, `tests/services/test_containers.py`, `tests/network/test_nat.py`, `tests/network/test_qos.py`, `tests/services/test_vpn.py`) and the shared ones in `tests/firmware/test_web_pages.py`; a LuCI session for the harness (`device`); the browser-verified scenarios in `tests/verified-elsewhere.toml`.
- `docs/services.md` and `docs/ops.md`: where each page is and what it does, beside the commands.
- CI: the seeds' new packages move the host-toolchain key; the change is verified on the emulator and in a browser locally, and by its pull request's run.
