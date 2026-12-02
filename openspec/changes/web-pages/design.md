# Design

## Context

- LuCI's pages are client-side views (`htdocs/luci-static/resources/view/**.js`) that read and write the router over ubus, through rpcd, as the session of the logged-in user: a menu entry (`/usr/share/luci/menu.d/*.json`) names its view and the ACL groups it depends on, and an ACL group (`/usr/share/rpcd/acl.d/*.json`) grants ubus methods, uci configurations and files. rpcd-mod-ucode serves ubus objects written in ucode from `/usr/share/rpcd/ucode/`, as `orbyt-metrics` does; a call runs inside rpcd, which answers nothing else until it returns.
- `luci.mk` builds a package's catalogues as `luci-i18n-<basename>-<lang>`, the basename being the package's name without `luci-<type>-`. The theme, `luci-theme-orbyt`, has the basename `orbyt`.
- Orbyt's own tools are commands: `orbyt-slot status|switch`, the health check's limits in `/etc/config/orbyt-ab` (orbyt-ab); `orbyt-sync`, `orbyt-update` and `/etc/config/orbyt-sync` (orbyt-sync), the releases in `/mnt/data/repo/releases/<tag>` with `current` linking one; `orbyt-data init|status` and `orbyt-snap now|prune|list` (orbyt-data); `orbyt-containers apply` (orbyt-containers), the declarations in `/mnt/data/containers/pods`, which the configuration push writes (`docs/ops.md`). einat is configured by `/etc/config/einat` and checked by its health check (tcx ingress and egress on the WAN device).
- The theme styles every class LuCI's stock theme styles (firmware/web-theme), and defines bootstrap's color variables (`--primary-color-high` and the rest) from its own tokens. Its action color and its success color are one emerald.
- LuCI's feed holds `luci-app-qosify` (one page under Network, its own stylesheet whose class colors fall back to the theme's primary, success, warning and error colors, and its own editors of `/etc/config/qosify` and `/etc/qosify/00-defaults.conf`) and `luci-app-tailscale-community` (an init script `tailscale-settings` that changes tailscaled's settings, dnsmasq's forwarding and the firewall's zones, and logs in and out). The image configures qosify at its first boot (`91-orbyt-datapath`) and patches the daemon and `qosify-status`; it logs Tailscale in through the configuration push, with a key only root reads, and keeps the firewall's `tailscale` zone itself.

## Goals / Non-Goals

**Goals:**
- Every tool and service of the image that an administrator configures or operates has a page, and Orbyt's own pages look and work alike: one order, LuCI's widgets, Simplified Chinese.
- A page does what its command does, no more: the commands stay the one implementation, and their tests keep covering them.
- What cannot be undone is asked first, and a disk is erased only by its name typed again, in the page and in the backend.
- What the configuration push owns stays the push's.

**Non-Goals:**
- Editing Pod declarations, logging Tailscale in or out, or changing tailscaled's settings in the web interface (D6).
- A page for the node exporter (an endpoint with nothing to operate), zram, the keyrings, the shell's plugins.
- Changing upstream pages' look beyond what the theme gives every page; patching luci-app-qosify (D8) unless its premise falls.
- Telling the running build's release tag: the image does not record it, and the page shows the running system's version as `/etc/os-release` has it.

## Decisions

### D1: One package, `luci-app-orbyt-pages`

The pages are one package of the image's feed, `feed/luci/luci-app-orbyt-pages`, built with `luci.mk` as the theme is: its views (`view/orbyt/*.js`), their shared module (`orbyt/page.js`), one menu file, one ACL group, one rpcd backend and one catalogue, `orbyt-pages`. One package keeps what the pages share in one place: the module that draws their state and asks before what cannot be undone, the backend's helpers, the strings. Its name is not `luci-app-orbyt`: that would build a second `luci-i18n-orbyt-zh-cn` beside the theme's.

The package depends on luci-base and rpcd-mod-ucode, not on the tools: each menu entry depends on its tool's file (`/usr/sbin/orbyt-slot`, `/usr/sbin/orbyt-sync`, `/usr/sbin/orbyt-data`, `/usr/sbin/orbyt-containers`, `/etc/init.d/einat`, `/usr/sbin/tailscale`), so that a page shows only where its tool is installed. `config/services.seed` selects it.

Alternatives considered: one package per tool, `luci-app-orbyt-ab` and so on (six copies of the shared module and the backend's helpers, or a seventh package for them); the pages in the theme's package (a theme that is not chosen would still carry the pages, and the stock theme would show none).

### D2: Where the pages are

Each page is where LuCI's own pages of its kind are, beside the pages the feeds brought:

| Menu | Page | Tool |
|---|---|---|
| System → Boot slots | `admin/system/orbyt-slots` | orbyt-ab |
| System → Release updates | `admin/system/orbyt-releases` | orbyt-sync |
| Services → Data disk | `admin/services/orbyt-data` | orbyt-data |
| Services → Containers | `admin/services/orbyt-containers` | orbyt-containers |
| Network → Full-cone NAT | `admin/network/orbyt-nat` | einat |
| VPN → Tailscale | `admin/vpn/orbyt-tailscale` | tailscale |

qosify's page stays where its package puts it, under Network.

Alternative considered: a menu group of Orbyt's own (the sidebar would sort the tools by who wrote them, not by what they are for; the data disk would sit away from the file sharing that needs it).

### D3: One order, LuCI's widgets, one module

Every page has the same shape, drawn by `orbyt/page.js`:

1. The page's title and one sentence of what it is for (`h2`, `.cbi-map-descr`).
2. **State**: one section (`.cbi-section`) of rows, a name and its value (`.table`, as Status → Overview draws), a state as a label of the theme's tones (`.label` with `success`, `warning`, `important`, `notice`), a use as LuCI's progress bar; lists as LuCI's tables (`.table.cbi-section-table`). The state is read again every five seconds (`poll`).
3. **Operations**: buttons in the section they act on (`.cbi-button` with LuCI's roles: `-action`, `-apply`, `-negative`); an operation that reboots, upgrades or erases opens LuCI's modal, says what will happen and runs only from its confirming button (D7). A running operation shows LuCI's spinner on its button; its outcome comes as LuCI's notification.
4. **Settings**: a `form.Map` of the tool's uci configuration, saved with LuCI's Save & Apply, where the tool has one.

The pages carry no stylesheet and set no style (firmware/web-pages): the theme draws them, and the stock theme too. A test reads the package's files for a stylesheet, a `style` element or attribute, and an `E()` call given a `style`.

### D4: A backend of fixed operations

The pages call one ubus object, `luci.orbyt`, served by `/usr/share/rpcd/ucode/luci.orbyt`. Each operation reads what the tool reads or runs the tool as its command line would, with arguments it checks itself (a Pod's or a device's name against what exists, an action against a list): no operation takes a command, a path or a file's contents. The ACL group `luci-app-orbyt-pages` grants the reading operations under `read` and the acting ones under `write`, and the configurations `orbyt-ab`, `orbyt-sync` and `einat`, and nothing else: no `file` grant, no `exec`. Waiting for a reboot needs no grant: LuCI's modal loads an image from the router until it answers.

An operation runs inside rpcd, which serves no other call meanwhile, so it is bounded: what takes longer than a moment (a sync, an upgrade, a disk's set-up or adoption, a Pod's start, stop or restart, the declarations played again, a switch that reboots) is started detached, its output to the system log under the tool's name, and the page follows it through the state it reads (a sync's lock, the disk's mount, the Pod's state, the log's last lines). What takes a moment (a snapshot, a Pod's logs, the upgrade image's check) runs and answers.

Premise (task 2.1): on the emulated R4S, how long each reading operation takes, podman's above all (`podman pod ps` and `podman ps` for a Pod with two containers), and that a detached command outlives the call and leaves rpcd answering. An operation that takes seconds gets cached or split before the page polls it.

| Operation | Reads or runs |
|---|---|
| `slots` | the running slot, U-Boot's variables (`orbyt.ab`), the health check's result |
| `slot_switch` | `orbyt-slot switch`, detached |
| `releases` | `/etc/os-release`, the data disk's mount, `current`, `releases/*` with their manifests, the sync's lock, its last log lines |
| `release_sync` | `orbyt-sync`, detached |
| `release_check` | the current release's image checked as sysupgrade checks it (`sysupgrade -T`) |
| `release_upgrade` | `orbyt-update`, with `-n` when the settings are not kept, detached |
| `disk` | the mount, `fstab.orbytdata`, the filesystem's use, the subvolumes, the snapshots, the USB disks (`orbyt-data disks`) with their filesystems |
| `disk_setup` | `orbyt-data init <device>` with the typed name as its confirmation, detached |
| `disk_adopt` | `orbyt-data adopt <device>`, which names the disk's filesystem in `fstab.orbytdata` and mounts it, detached |
| `snapshot` | `orbyt-snap now` |
| `pods` | the declarations, `podman pod ps`, `podman ps`, each Pod's address |
| `pod` | `podman pod start|stop|restart <name>`, detached |
| `pod_logs` | `podman pod logs --names --tail 200 <name>` |
| `pod_declaration` | `<name>.yaml` and `<name>.options`, as text |
| `pods_apply` | `orbyt-containers apply`, detached |
| `nat` | einat's instance, the WAN device's address, its tcx programs (as the health check reads them) |
| `tailscale` | `tailscale status --json`, the advertised routes (`tailscale debug prefs`) |

Two tools gain what the backend would otherwise rebuild from their insides. `orbyt-slot status --json` prints the state it describes as JSON: the running and the other slot, confirmed, on trial with the boot count and its limit, or unknown, and the last health check's result. `orbyt-data disks` lists the USB disks `init` would take, and `orbyt-data adopt <device>` takes in a disk that holds a data disk's filesystem: it names the filesystem's UUID in `fstab.orbytdata` and mounts it, the steps `docs/services.md` gave by hand.

### D5: What each page shows

- **Boot slots**: the current slot, confirmed or on trial (boot *n* of three), the last health check's result, time and failed checks; the switch to the other slot (D7); the health check's total time, interval and per-check limit and the trial's deadline, each a whole number of seconds.
- **Release updates**: the running system (`PRETTY_NAME` and `BUILD_ID`), the board's device, the channel; the local repository's current release (its tag, the build's commit, when it became current) and each kept release; a sync running or how the last ended, from the system log, where the page's sync, the mount's and cron's daily one write. Operations: sync now; upgrade to the current release (D7), the configuration kept unless the administrator unticks it. Settings: channel (stable or candidate) and the releases kept; the Releases API and the repository under an advanced tab. Without the data disk, the page says that there is no local repository and offers no sync.
- **Data disk**: mounted or not, the disk's device, UUID, size, use and space left; the subvolumes; each snapshotted subvolume's snapshots, newest first; take snapshots now. Below, the USB disks (device, size, model, filesystem and label): a disk that holds a data disk's filesystem while the router names none can be taken in; any other can be set up (D7). A disk that is the data disk offers neither.
- **Containers**: the data disk's mount (the Pods need it); each declared Pod: its state, its containers with image and state, its address; start, stop, restart, logs, declaration. Below them, play the declarations again. A declaration whose Pod does not exist shows as not played. The declaration opens read-only, with a sentence that the configuration push writes it.
- **Full-cone NAT**: einat running or not, the WAN device, its IPv4 address, einat on its ingress and egress; settings: enabled, interface, port range (two port numbers, below 32768 or above 60999, the kernel's ephemeral range), the mark read-only with a sentence of what names it. A changed range does not move port mapping's limits, which were written from einat's range at the first boot: the page says so and links port mapping's page.
- **Tailscale**: the daemon running, logged in or not (Tailscale's backend state), the tailnet, the node's name, DNS name, addresses, advertised routes and whether it offers an exit node, Tailscale's health warnings; each peer's name, addresses, operating system, online or when last seen, and how it is reached (directly at an address, or through a relay). Logged out, the page says that the configuration push logs the node in, and how (`docs/ops.md`).

### D6: What the push owns, the pages show

The configuration push writes the Pods' declarations and logs Tailscale in (`docs/ops.md`); the private repository is their one source. A change made in the web interface would be undone, or would undo the repository, at the next push, as an edit to honk's configuration in LuCI would be refused. The containers' page shows a declaration and does not change it; Tailscale's page changes nothing. The settings the pages do offer, the health check's limits, the sync's and einat's, are the image's defaults, which the push may also set: a push's value wins at the next push, as for every package's configuration, and the push stops while LuCI holds unsaved changes to it.

### D7: Asked first, and the name typed again

The switch of slot, the upgrade and the set-up of a disk open LuCI's modal, which says what will happen (the reboot, the slot written, the disk erased) and has the confirming button in the danger role. The set-up asks for the disk's device name, as `orbyt-data init` does, and the backend refuses a set-up whose typed name is not the disk's, so that no other client of the backend erases a disk by mistake either. While the router reboots, the page waits for it as LuCI's own reboot does (`ui.awaitReconnect`).

### D8: QoS: the feed's page, the theme's colors

`luci-app-qosify` is selected in `config/datapath.seed`, beside qosify. It shows the daemon's state, each interface's shaping and the classes' counters, and edits the daemon's configuration and rules files; the image changes neither file's place (its own rules are `/etc/qosify/50-orbyt.conf`, which the defaults list loads).

Premise (task 2.2): on the emulated R4S, the page's sources answer with the image's qosify: `ubus call qosify status`, `qosify-status` (patched to name each interface's ifb as the daemon does), `get_stats`, and the page's checks of the configuration report nothing wrong with the image's own. A source that does not, or a check that calls the image's configuration wrong, gets its own decision.

The page colors its classes with its own variables, which fall back to the theme's primary, success, warning and error colors for four of them: in Orbyt's theme the first two are one emerald. The theme sets the page's thirteen class colors itself, from its palette (the graphs' series and the tones), each distinct from the others, in light and in dark, on a selector stronger than the page's own.

### D9: Tailscale: a page of our own, read-only

The feed's page for Tailscale changes what the image and the push own: its init script rewrites tailscaled's settings, dnsmasq's forwarding and the firewall's zones, and the page logs in and out. Tailscale's page here reads `tailscale status --json` and the advertised routes, through the backend, and offers no operation.

Premise (task 2.3): the fields of `tailscale status --json` and `tailscale debug prefs` of the image's Tailscale, logged in to the sandbox's tailnet and logged out.

### D10: Tests

Each page's scenarios are tested in its capability's module, through the backend as the page calls it: a session of root, logged in as LuCI's login does (rpcd's `session login`, the image's password empty), calling `luci.orbyt` over the web server's ubus endpoint, its answers compared with the tool's own (`orbyt-slot status`, the repository's files, `orbyt-snap list`, `podman`, `bpftool`, `tailscale status`), and its operations' effects read on the router. The harness gets the session (`device`). The shared scenarios are in `tests/firmware/test_web_pages.py`: every operation refused without a session; the ACL's grants; every string of the views and the menu in the catalogue, and the catalogue on the router; no stylesheet or style in the package's files.

What a browser shows, the order of each page, its refresh, the modals and the NAT page's refused range, is verified in a browser on the emulated router, light and dark, at 1280 and 375 pixels, in the image's theme and the stock one, and recorded in `tests/verified-elsewhere.toml`. The QoS colors' scenario reads the theme's stylesheet.

## Risks / Trade-offs

- [A reading operation slow enough to stall rpcd while a page polls it] → premise 2.1 measures them; a slow one is cached between polls.
- [luci-app-qosify, upstream's, changes under a bump] → its scenario's test reads its sources on every run; a bump that breaks them fails it.
- [Settings both in a page and in the push] → the push's value wins at the next push, and the push stops on unsaved changes (D6); the pages offer only the image's defaults.

## Open Questions

None.
