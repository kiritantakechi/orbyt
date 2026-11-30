# Design

## Context

- procd's list of a service, `ubus call service list '{"name": …}'`, was parsed in `services/terminal.py`, `accounting.py`, `mapping.py`, `tunnel.py` (twice) and `ddns.py`, and in `tests/services/test_containers.py`: for the running instances' processes, an instance's command, or how often procd started one again.
- `services/ddns.py`, `certs.py` and `tunnel.py` each named their template under `scripts/config-init.d/uci`, dropped its comments, replaced its placeholders and appended the lines that name and enable a section; `ddns.commit`, `certs.apply` and `tunnel.commit` each ran `uci -q batch` on a heredoc and committed, as `services/vpn.py` and the containers' test did inline.
- `logread -e <service> | tail -n 20` stood in the waits' notes of five modules and two tests.
- A file "readable by root alone" was `ls -ln` and a comparison with `-rw-------`, `0`, `0` in the tests of dynamic DNS, the certificates, the tunnel and the config push; every process's arguments were a shell loop over `/proc/[0-9]*/cmdline` in the same four.
- `tests/services/test_web_terminal.py`, `tests/release/test_device_sync.py` and `tests/testing/test_emulation.py` each named a file under the router's `/tmp` themselves, one of them under a lint exception.
- The image's root file system holds `luci-app-ddns.json` with `admin/services/ddns`, `ddns.zh-cn.lmo` and `acme.zh-cn.lmo` (looked at in the R4S's dev image of e3fc44a).

## Goals / Non-Goals

**Goals:**
- What every service's tests ask of the router, asked in one place, in `device`; a service's module left with what is that service's alone.
- The two pages' specs and tests saying what the image does.

**Non-Goals:**
- What the tests assert, beyond the two pages: every other change keeps a test's commands and comparisons as they were.
- The reports a failed test gathers (`datapath.ROUTER_STATE`, the file sharing's state, einat's notes): each is one shell command of several, printed as it is, and parses nothing.
- The firmware, the scripts and the workflows.

## Decisions

### D1. The router answers for its services

`Router.instances(service)` returns procd's instances of a service by name, each an `Instance` of its process (none while it has ended), its command and its respawn count; `Router.pids(service)` returns the running ones' processes. The modules' own `LIST` constants and parses go: the terminal's instances by port, the accounting daemon's command, the mapping daemon, the connector and its respawns, the dynamic DNS updaters, and the test's "is orbyt-sync running" are these two calls. `Router.log(by, lines=20)` is the log's last lines of one writer, for a wait's notes.

### D2. One batch of settings

`Router.uci(batch, *packages)` runs a batch through `uci batch` and commits the packages named, and reloads nothing: what takes the settings up is the caller's to say. uci's batch ends well whatever line it refuses and says why on its standard error, so a batch it says anything of fails, as the push's dry run takes it, and the packages are reverted instead. `services.config.batch(template, secrets, *more)` is a push's template as a test applies it, made as scripts/config-push.sh makes it: its comments and blank lines dropped, its `@path@` placeholders replaced by the test's secrets quoted for uci, a placeholder with no secret an error, and the caller's lines appended. `services.config.skeleton(config)` reads a template by its configuration's name. `ddns.batch`, `certs.batch` and `tunnel.batch` keep their signatures and are these with the service's names; a unit test holds each to its template.

### D3. A file's mode, the processes' arguments, the scratch directory

`Router.listed(path)` returns a file's mode, owner and group as `ls -ln` shows them, and `device.paths.ROOT_ALONE` is what they are for a file that root alone reads and writes. `device.arguments.command_lines(router)` returns every process's arguments; the config push's watcher, which runs the loop on the router while a push runs, takes the loop from the same constant. The three scratch files go through `device.paths.scratch`, and the lint exception with them.

### D4. The two pages

"Dynamic DNS in the web interface" and "Certificates in the web interface" gain "in Simplified Chinese when that is the interface's language", in the words of the stack's other pages. Their scenarios keep their names; each gains the catalogue, and dynamic DNS's the menu, which the certificates' has. The tests assert the menu's entry and that the catalogue is there and not empty, as the tests of the other pages do.

### D5. The documents

docs/conventions.md names the four marked batches of first-boot defaults, and in the harness's section what the router answers once and what a service's module adds. `openspec/specs/.gitkeep` goes.

## Risks / Trade-offs

- The emulator does not run where this change was made, so the services' suites were not run there. The helpers are covered by unit tests on a router that answers from recorded output, the three batches were compared with the ones the old code made, and the release verification runs the suites on both boards.
