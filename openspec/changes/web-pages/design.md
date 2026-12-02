# Design

## Context

- LuCI's pages are client-side views (`htdocs/luci-static/resources/view/**.js`) that read and write the router over ubus, through rpcd, as the session of the logged-in user: a menu entry (`/usr/share/luci/menu.d/*.json`) names its view and the ACL groups it depends on, and an ACL group (`/usr/share/rpcd/acl.d/*.json`) grants ubus methods, uci configurations and files. rpcd-mod-ucode serves ubus objects written in ucode from `/usr/share/rpcd/ucode/`, as `orbyt-metrics` does; a call runs inside rpcd, which answers nothing else until it returns.
- `luci.mk` builds a package's catalogues as `luci-i18n-<basename>-<lang>`, the basename being the package's name without `luci-<type>-`. The theme, `luci-theme-orbyt`, has the basename `orbyt`.
- Orbyt's own tools are commands: `orbyt-slot status|switch`, the health check's limits in `/etc/config/orbyt-ab` (orbyt-ab); `orbyt-sync`, `orbyt-update` and `/etc/config/orbyt-sync` (orbyt-sync), the releases in `/mnt/data/repo/releases/<tag>` with `current` linking one; `orbyt-data init|status` and `orbyt-snap now|prune|list` (orbyt-data); `orbyt-containers apply` (orbyt-containers), the declarations in `/mnt/data/containers/pods`, which the configuration push writes (`docs/ops.md`). einat is configured by `/etc/config/einat` and checked by its health check (tcx ingress and egress on the WAN device).
- The theme styles every class LuCI's stock theme styles (firmware/web-theme), and defines bootstrap's color variables (`--primary-color-high` and the rest) from its own tokens. Its action color and its success color are one emerald.
- LuCI's feed holds `luci-app-qosify` (one page under Network, its own stylesheet whose class colors fall back to the theme's primary, success, warning and error colors, and its own editors of `/etc/config/qosify` and `/etc/qosify/00-defaults.conf`) and `luci-app-tailscale-community` (an init script `tailscale-settings` that changes tailscaled's settings, dnsmasq's forwarding and the firewall's zones, and logs in and out). The image configures qosify at its first boot (`91-orbyt-datapath`) and patches the daemon and `qosify-status`; it keeps the firewall's `tailscale` zone itself. The configuration push logs Tailscale in with a key only root reads, through `tailscale up --reset --force-reauth` with its options (the LAN advertised, Tailscale's DNS off), and runs it only when the key or the options changed since its last push.
- Tailscale's CLI (1.104 in the image) sets the node's preferences with `tailscale set` and prints them by the same names with `tailscale get --json`; `tailscale up` refuses a change unless it names every setting that is not a default, or resets the others (`--reset`); a bare `tailscale up` only connects a logged-in node again, and `tailscale down` disconnects it. A login without a key leaves its link in `tailscale status --json` (`AuthURL`), and completes once the link is opened, whether the command still waits or not. `tailscale logout` deletes the node's profile: its settings go back to Tailscale's defaults.

## Goals / Non-Goals

**Goals:**
- Every tool and service of the image that an administrator configures or operates has a page, and Orbyt's own pages look and work alike: one order, LuCI's widgets, Simplified Chinese.
- A page does what its command does, no more: the commands stay the one implementation, and their tests keep covering them.
- What cannot be undone is asked first, and a disk is erased only by its name typed again, in the page and in the backend.
- What the configuration push alone writes stays the push's; where the push and a page both act, on Tailscale, which one wins when is said on the page and in `docs/ops.md`.
- One naming: a page's view, menu entry and reading operation share its name; an acting operation is named after its page and the command it runs.

**Non-Goals:**
- Editing Pod declarations in the web interface (D6).
- Tailscale's settings that do not fit the router (D9): another node as the router's exit node, Tailscale's DNS, Tailscale SSH.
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
| Services → Data disk | `admin/services/orbyt-disk` | orbyt-data |
| Services → Containers | `admin/services/orbyt-pods` | orbyt-containers |
| Network → Full-cone NAT | `admin/network/orbyt-nat` | einat |
| VPN → Tailscale | `admin/vpn/orbyt-tailscale` | tailscale |

qosify's page stays where its package puts it, under Network. Each page has one name, the last part of its path: its view is `view/orbyt/<name>.js` and its reading operation is `<name>` (D4).

Alternative considered: a menu group of Orbyt's own (the sidebar would sort the tools by who wrote them, not by what they are for; the data disk would sit away from the file sharing that needs it).

### D3: One order, LuCI's widgets, one module

Every page has the same shape, drawn by `orbyt/page.js`:

1. The page's title and one sentence of what it is for (`h2`, `.cbi-map-descr`).
2. **State**: one section (`.cbi-section`) of rows, a name and its value (`.table`, as Status → Overview draws), a state as a label of the theme's tones (`.label` with `success`, `warning`, `important`, `notice`), a use as LuCI's progress bar; lists as LuCI's tables (`.table.cbi-section-table`). The state is read again every five seconds (`poll`).
3. **Operations**: buttons in the section they act on (`.cbi-button` with LuCI's roles: `-action`, `-apply`, `-negative`); an operation that reboots, upgrades or erases opens LuCI's modal, says what will happen and runs only from its confirming button (D7). A running operation shows LuCI's spinner on its button; its outcome comes as LuCI's notification.
4. **Settings**: a `form.Map` of the tool's uci configuration, saved with LuCI's Save & Apply, where the tool has one; Tailscale's, which are no uci configuration, a `form.JSONMap` under a Save & Apply of its own that calls the backend, with nothing to save apart, reset or apply unchecked (D9).

The module gives each view the same parts: `operations()` declares, at the view's top, the backend's operations it calls, by the backend's names; `follow()` draws the first state and reads the next every five seconds; `Panel` draws a state; `rows()`, `table()`, `list()`, `label()` and `time()` draw its parts, and `messages()` the tool's last lines in the system log, the panel's whole width under them; `action()`, `button()` and `field()` draw an operation and a dialog's field; `ask()` asks before what cannot be undone, `dialog()` asks for what an operation takes, `show()` shows what it answered, `footer()` draws a page's own Save & Apply; `done()` says how an operation ended, each failure by the name the backend gives it.

The pages carry no stylesheet and set no style (firmware/web-pages): the theme draws them, and the stock theme too. A test reads the package's files for a stylesheet, a `style` element or attribute, and an `E()` call given a `style`.

### D4: A backend of fixed operations

The pages call one ubus object, `luci.orbyt`, served by `/usr/share/rpcd/ucode/luci.orbyt`. Each operation reads what the tool reads or runs the tool as its command line would, with arguments it checks itself (a Pod's or a device's name against what exists, a route or a name against its form): no operation takes a command, a path or a file's contents. A page reads one operation, named as the page is (`slots`, `releases`, `disk`, `pods`, `nat`, `tailscale`); each operation that acts is named after its page, in the singular where it acts on one thing, and the command it runs: `slot_switch` runs `orbyt-slot switch`, `pod_stop` runs `podman pod stop`, `tailscale_logout` runs `tailscale logout`. The ACL group `luci-app-orbyt-pages` grants the reading operations under `read` and the acting ones under `write`, and the configurations `orbyt-ab`, `orbyt-sync` and `einat`, and nothing else: no `file` grant, no `exec`. Waiting for a reboot needs no grant: LuCI's modal loads an image from the router until it answers.

An operation runs inside rpcd, which serves no other call meanwhile, so it is bounded: what takes longer than a moment (a sync, an upgrade, a disk's set-up or adoption, a Pod's start, stop or restart, the declarations played again, a switch that reboots, a Tailscale login or logout, which wait on the control server) is started detached, its output to the system log under the tool's name, and the page follows it through the state it reads (a sync's lock, the disk's mount, the Pod's state, Tailscale's state and login link, the log's last lines). What takes a moment (a snapshot, a Pod's logs, the upgrade image's check, Tailscale's settings, a disconnect, a connect bounded to five seconds) runs and answers.

Premise (task 2.1): on the emulated R4S, how long each reading operation takes, podman's above all (`podman pod ps` and `podman ps` for a Pod with two containers), and that a detached command outlives the call and leaves rpcd answering. An operation that takes seconds gets cached or split before the page polls it.

| Operation | Reads or runs |
|---|---|
| `slots` | the running slot, U-Boot's variables (`orbyt.ab`), the health check's result, the switch's last log lines |
| `slot_switch` | `orbyt-slot switch`, detached; refused, here and by `orbyt-slot`, while U-Boot's environment cannot be read |
| `releases` | `/etc/os-release`, the data disk's mount, `current`, `releases/*` with their manifests, the sync's lock, its and the upgrade's last log lines |
| `release_sync` | `orbyt-sync`, detached |
| `release_check` | `orbyt-update -T`: the image the upgrade would write, checked as sysupgrade checks it |
| `release_upgrade` | `orbyt-update`, with `-n` when the settings are not kept, detached |
| `disk` | the mount, `fstab.orbytdata`, the filesystem's use, the subvolumes, the snapshots, the USB disks (`orbyt-data disks`, which says which hold a data disk's filesystem for `adopt`) with their filesystems (one `block info`), the set-up's lock |
| `disk_snapshot` | `orbyt-snap now` |
| `disk_init` | `orbyt-data init <device>` with the typed name as its confirmation, detached |
| `disk_adopt` | `orbyt-data adopt <device>`, which names the disk's filesystem in `fstab.orbytdata` and mounts it, detached |
| `pods` | the declarations, `podman pod ps`, `podman ps`, each Pod's address |
| `pod_start`, `pod_stop`, `pod_restart` | `podman pod start`, `stop` or `restart <name>`, detached |
| `pod_logs` | `podman pod logs --names --tail 200 <name>` |
| `pod_declaration` | `<name>.yaml` and `<name>.options`, as text |
| `pods_apply` | `orbyt-containers apply`, detached |
| `nat` | einat's instance, the WAN device's address, its tcx programs (as the health check reads them) |
| `tailscale` | `tailscale status --json`, the settings (`tailscale get --json`), the LAN's prefix (`ifstatus lan`), the last log lines |
| `tailscale_login` | `tailscale up --reset --force-reauth` with the node's settings, Tailscale's DNS off, the control server and the auth key given, detached (D9) |
| `tailscale_logout` | `tailscale logout`, detached |
| `tailscale_up`, `tailscale_down` | a bare `tailscale up`, bounded to five seconds; `tailscale down` |
| `tailscale_set` | `tailscale set` with the name, the routes, the exit node offer and the routes' acceptance (D9) |

Two tools gain what the backend would otherwise rebuild from their insides. `orbyt-slot status --json` prints the state it describes as JSON: the running and the other slot, confirmed, on trial with the boot count and its limit, or unknown, and the last health check's result. `orbyt-data disks` lists the USB disks `init` would take, and `orbyt-data adopt <device>` takes in a disk that holds a data disk's filesystem: it names the filesystem's UUID in `fstab.orbytdata` and mounts it, the steps `docs/services.md` gave by hand.

### D5: What each page shows

- **Boot slots**: the current slot, confirmed or on trial (boot *n* of three), the last health check's result, time and failed checks; the switch to the other slot (D7); the health check's total time, interval and per-check limit and the trial's deadline, each a whole number of seconds.
- **Release updates**: the running system (`PRETTY_NAME` and `BUILD_ID`), the board's device, the channel; the local repository's current release (its tag, the build's commit, when it became current) and each kept release; a sync running or how the last ended, from the system log, where the page's sync, the mount's and cron's daily one write. Operations: sync now; upgrade to the current release (D7), the configuration kept unless the administrator unticks it. Settings: channel (stable or candidate) and the releases kept; the Releases API and the repository under an advanced tab. Without the data disk, the page says that there is no local repository and offers no sync.
- **Data disk**: mounted or not, the disk's device, UUID, size, use and space left; the subvolumes; each snapshotted subvolume's snapshots, newest first; take snapshots now. Below, the USB disks (device, size, model, filesystem and label): a disk that holds a data disk's filesystem while the router names none can be taken in; any other can be set up (D7). A disk that is the data disk offers neither.
- **Containers**: the data disk's mount (the Pods need it); each declared Pod: its state, its containers with image and state, its address; start, stop, restart, logs, declaration. Below them, play the declarations again. A declaration whose Pod does not exist shows as not played. The declaration opens read-only, with a sentence that the configuration push writes it.
- **Full-cone NAT**: einat running or not, the WAN device, its IPv4 address, einat on its ingress and egress; settings: enabled, interface, port range (two port numbers, below 32768 or above 60999, the kernel's ephemeral range), the mark read-only with a sentence of what names it. A changed range does not move port mapping's limits, which were written from einat's range at the first boot: the page says so and links port mapping's page.
- **Tailscale**: the daemon running, connected, disconnected, logged in or not, or waiting on its login link, which it shows to open; the tailnet, the node's name, DNS name, addresses, the routes it advertises and whether it offers itself as an exit node, each approved by the tailnet's administrator or waiting, its key's expiry, Tailscale's health warnings, the last lines of a login; each peer's name, addresses, operating system, online or when last seen, how it is reached (directly at an address, or through a relay) and whether it is an exit node. Operations: log in, with a control server (Tailscale's when none is given) and an auth key (a link when none is given), or log out (asked first: the node leaves the tailnet and its settings go back to Tailscale's defaults); once logged in, connect or disconnect. Settings, applied at once: the name, the advertised routes (the LAN offered), the exit node offer, the acceptance of other nodes' routes. The page loads again when the node logs in or out, to show the settings that came with it.

### D6: What the push owns, the pages show; Tailscale, both

The configuration push writes the Pods' declarations (`docs/ops.md`); the private repository is their one source. A change made in the web interface would be undone, or would undo the repository, at the next push, as an edit to honk's configuration in LuCI would be refused. The containers' page shows a declaration and does not change it. The settings the pages offer, the health check's limits, the sync's and einat's, are the image's defaults, which the push may also set: a push's value wins at the next push, as for every package's configuration, and the push stops while LuCI holds unsaved changes to it.

Tailscale is logged in by both. The push logs in only when its key or its options changed since its last push, and its login (`--reset`) sets the node's settings to its options: the LAN advertised, nothing else. Between such pushes, the page's login, logout, connection and settings stand; a router whose private repository holds no Tailscale key is the page's alone. The page and `docs/ops.md` say so.

### D7: Asked first, and the name typed again

The switch of slot, the upgrade and the set-up of a disk open LuCI's modal, which says what will happen (the reboot, the slot written, the disk erased) and has the confirming button in the danger role. The set-up asks for the disk's device name, as `orbyt-data init` does, and the backend refuses a set-up whose typed name is not the disk's, so that no other client of the backend erases a disk by mistake either. While the router reboots, the page waits for it as LuCI's own reboot does (`ui.awaitReconnect`), once it has gone down: a router still answering three minutes after the switch or the upgrade did not reboot, and the page says so over its tool's last messages. An upgrade without the settings is awaited at the image's own address as well. `orbyt-data` holds a lock while it sets up or takes in a disk, which the page reads, so that a second run, from the page or not, is refused.

### D8: QoS: the feed's page, the theme's colors

`luci-app-qosify` is selected in `config/datapath.seed`, beside qosify. It shows the daemon's state, each interface's shaping and the classes' counters, and edits the daemon's configuration and rules files; the image changes neither file's place (its own rules are `/etc/qosify/50-orbyt.conf`, which the defaults list loads).

Premise (task 2.2): on the emulated R4S, the page's sources answer with the image's qosify: `ubus call qosify status`, `qosify-status` (patched to name each interface's ifb as the daemon does), `get_stats`, and the page's checks of the configuration report nothing wrong with the image's own. A source that does not, or a check that calls the image's configuration wrong, gets its own decision.

The page colors its classes with its own variables, which fall back to the theme's primary, success, warning and error colors for four of them: in Orbyt's theme the first two are one emerald. The theme sets the page's thirteen class colors itself, from its palette (the graphs' series and the tones), each distinct from the others, in light and in dark, on a selector stronger than the page's own.

### D9: Tailscale: a page of our own

The feed's page for Tailscale changes what the image owns: its init script rewrites dnsmasq's forwarding and the firewall's zones, and sets the node's settings from a uci configuration of its own. Tailscale's page here leaves the firewall and dnsmasq as the image has them and drives Tailscale through its own CLI, as an administrator over SSH would:

- **Settings** are the node's preferences, read with `tailscale get --json` and written with `tailscale set`, by the CLI's names: `hostname`, `advertise-routes`, `advertise-exit-node`, `accept-routes`. The backend takes a name that is a DNS label or nothing (the hostname then), at most 32 routes, none a default route (the exit node's offer advertises those), and two booleans; `tailscale set` checks the routes once more. The settings that do not fit a router that runs honk and dnsmasq are not offered: Tailscale's DNS stays off (dnsmasq answers the LAN), another node as the router's exit node would take the router's and the LAN's traffic past honk, and Tailscale SSH would open a second SSH beside the LAN's.
- **A login** is the push's command, `tailscale up --reset --force-reauth`, with the node's settings as `tailscale get` gives them and `--accept-dns=false`, so that it keeps them, and `--login-server` when a control server is given. With an auth key, the backend writes the key to a file of its own, mode 0600 in `/tmp`, passes it as `--auth-key=file:` and removes it when the command ends: never on a command line, never in the log. Without one, Tailscale prints its login link, which `tailscale status --json` keeps (`AuthURL`) and the page shows; the login completes when the link is opened, the command waiting up to ten minutes for it. A new login replaces one that waits: the backend stops the waiting command first. A login is refused while the node is logged in.
- **A logout** is `tailscale logout`, asked first. Tailscale deletes the node's profile with it, so the settings go back to Tailscale's defaults.
- **Connect and disconnect** are a bare `tailscale up`, which connects a logged-in node with its settings as they are, and `tailscale down`; the node stays logged in, and stays disconnected over a reboot.

The backend's answers name each failure: `stopped` (tailscaled is not running), `logged_in`, `logged_out`, `running` (a logout runs), `login` (a control server or key of the wrong form), `settings`, and `set`, `up`, `down` with what the command said.

Premise (task 2.3): the image's Tailscale answers these commands as Tailscale's own sources (1.104.6) and a local check with 1.104.5 against headscale 0.29.7 show: `tailscale get --json`'s names and values, a login through a link that completes after the command stopped waiting, a login with a key file, a bare `up` after a `down`, a logout that resets the settings.

### D10: Tests

Each page's scenarios are tested in its capability's module, through the backend as the page calls it: a session of root, logged in as LuCI's login does (rpcd's `session login`, the image's password empty), calling `luci.orbyt` over the web server's ubus endpoint, its answers compared with the tool's own (`orbyt-slot status`, the repository's files, `orbyt-snap list`, `podman`, `bpftool`, `tailscale status` and `get`), and its operations' effects read on the router: Tailscale's login through headscale, by a link the test registers as headscale's administrator or with a preauth key. The harness gets the session (`device`). The shared scenarios are in `tests/firmware/test_web_pages.py`: every operation refused without a session; the ACL's grants; every string of the views and the menu in the catalogue, and the catalogue on the router; no stylesheet or style in the package's files.

What a browser shows, the order of each page, its refresh, the modals and the NAT page's refused range, is verified in a browser on the emulated router, light and dark, at 1280 and 375 pixels, in the image's theme and the stock one, and recorded in `tests/verified-elsewhere.toml`. The QoS colors' scenario reads the theme's stylesheet.

## Risks / Trade-offs

- [A reading operation slow enough to stall rpcd while a page polls it] → premise 2.1 measures them; a slow one is cached between polls.
- [luci-app-qosify, upstream's, changes under a bump] → its scenario's test reads its sources on every run; a bump that breaks them fails it.
- [Settings both in a page and in the push] → the push's value wins at the next push, and the push stops on unsaved changes (D6); the pages offer only the image's defaults.
- [The push's Tailscale login sets anew what the page set] → only when the push's key or options change; the page and `docs/ops.md` say so (D6).
- [Tailscale's CLI changes its settings' names or its login under a bump] → the Tailscale scenarios run each of the page's operations on every run; a bump that changes them fails them.

## Open Questions

None.
