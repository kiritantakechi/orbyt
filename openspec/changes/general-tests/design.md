# Design

## Context

- The drill (`orbyt_tests/services/drill.py`) boots the drill base, pushes a configuration, syncs the signed candidate, upgrades and waits for the confirmation or the rollback; `configuration_kept()` reads back the commands the push recorded. CI's drill job runs it from the latest stable release, after signing, on main and bump branches; system-test's `release` suite runs it from the build to itself with the session's test keys.
- `uci-defaults` scripts guard themselves with a marker that `keep.d` carries, so a kept configuration never sees a first boot's setting again: by the owner's decision of 2026-12-12 there are no migrations, and a fresh install with the same configuration is what an upgrade must equal.
- procd lists every instance with `ubus call service list`: its pid, whether it runs, its `respawn` (or `respawn_policy`) and its `jail`. A jailed instance's pid is ujail's; the daemon is its child.
- LuCI's menu endpoint (`admin/menu`) returns the menu for the session: a node whose `depends` fail carries `satisfied: false`, and a node without a title is a route, not an entry. The theme draws a view into `#view`, which shows a spinner until the view's `render()` resolves.
- On 2026-12-13 the R4S image of the 2026-12-11 release, booted in stock QEMU in a cloud container with a data disk: two factory boots differed in `network.globals.ula_prefix` alone; every running instance killed came back within 21 s but ksmbd's server and the log file's `logread`, which have no respawn; killing ubusd left rpcd's and dnsmasq's objects off the bus; 55 pages of the menu drew without a script error, four of them wider than the window.

## Decisions

### D1. An upgrade ends as a fresh install does

Once the drill's candidate is confirmed and its configuration kept, the drill records the router's state, makes the same router again from a fresh install of the candidate, and requires the same state. The state (`orbyt_tests/device/state.py`) is what a configuration decides and an administrator would see differ:

- every uci option, as `uci show` prints it, one line each, in any order;
- the enabled init scripts, by their `/etc/rc.d` links;
- the instances procd holds, and of those it respawns, whether each runs;
- the listening sockets outside the kernel's ephemeral range, whose ports are chosen per start; each by its address's device, since a unique local or link-local address the first boot made, and the WAN's from the ISP, differ between installs and sessions;
- the accounts: each user's and group's name and id.

A value the first boot generates differs between any two installs; `GENERATED` names each such uci option, with why (`network.globals.ula_prefix`, a random prefix of RFC 4193). Nothing else is excused: a difference is a finding.

The state is read once it has settled, two reads five seconds apart agreeing, on either side, so that a service the push restarted counts as it runs.

The first run, upgrading and resetting the 2026-12-11 release in QEMU, found one: block detect's mounts (`10-fstab`), written at the first boot, name the boot disk's partitions, the slot's own overlay and any disk plugged in then, so a router upgraded from slot A keeps A's overlay while a fresh install of slot B names B's, and a reset with the data disk plugged in names it twice. None is mounted. `80-orbyt-data` drops them when it writes the data disk's mount.

The fresh install is the same router after `firstboot -y && reboot`: the candidate's own slot without its overlay, the data disk still plugged in. It is set up as the drill's base was, in the same order: the harness's key, the session's release keys, the ISP's account, dnsmasq's exceptions for the emulated internet, the test CA, the data disk adopted (`orbyt-data adopt`, as an administrator takes a disk in after a reset), the same configuration repository pushed again, and the drill's own settings. `Drill` keeps the repository it pushed, and the fixtures that set up the base call the same functions.

Alternatives: comparing files under `/etc` would compare host keys, generated certificates and caches, each needing an excuse; booting the candidate's factory image beside the upgraded router would need a second emulator per job.

### D2. Every pull request drills from the latest stable release

The drill job runs for pull requests too. Without signing, the model's fixtures sign the candidate with the session's test keys, as system-test does; in the drill-base profile the candidate is not the build the emulator boots but the run's own build beside it (`out/<board>/ci`), which a fixture names (`candidate_output`). The base, a release image, trusts the session's keys for the drill, as system-test's router does. The drill check (`scripts/drill-check.sh`) takes `--pull-request`: there a drill must pass; on a push the drills may be skipped only with signing, before the release keys exist.

system-test's drill, the build to itself, stays: it checks the writer side of every kept file on every board, and runs while no stable release exists.

### D3. The drill's configuration as a router in use has it

The drill's configuration repository gets templates for uhttpd (HTTP on 20080 sent on to HTTPS on 20443), dnsmasq (no resolver of the WAN's, every name through honk at `127.0.0.1#5353`, NXDOMAIN for the names that turn browsers' own DNS and iCloud Private Relay off), the firewall (DNS and IPv6 to the WAN rejected) and nlbwmon (the containers' and WireGuard's networks), as the maintainer's configuration has them; the drill records a command for each and finds it again after the upgrade. The health check must then find the web interface on its own ports, the class of the port-80 rollback of 2026-12-12.

The LAN keeps IPv6: the sandbox's clients take it, and the datapath's wait counts on it.

The configuration has fourteen services, and the push waits a minute or more after each, however little it changed: every daemon procd may be restarting must have had the time to stop, twice honk's `term_timeout` of 30 s (`config-push.d/device.uc` `quiet()`). Pushed to the cloud's QEMU rig, it took 935 s: the first PR run's R4S drill was stopped at the tests' 900 s. The tests give a push 30 minutes, and a push stopped there leaves all it said in the failure's report (an exception note). The drill pushes twice, to the router it upgrades and to the fresh install, so its module runs in a suite of its own, `drill`, apart from the release suite's other modules (build/ci "System tests within job time limits").

### D4. Every service started again when it ends

`test_every_service_is_started_again_when_killed` runs on the fullest router the harness makes: online, honk running, the data disk with the app Pod. For each instance procd holds and runs, one at a time and in procd's order, it records the instance's listening sockets (D1's rule) and the bus's objects, kills the daemon with SIGKILL (the instance's pid, or a jail's children), and waits until procd runs the instance again with a new pid, every socket listens again and every object is back. Each instance is a subtest, so one that fails leaves the others' results. Sockets are compared by device: on the second PR run's R4S, dnsmasq listened again on podman's bridge and the Pod's veth, whose link-local addresses had changed meanwhile. A socket on an address no device holds is left out: on the third run's R6S, dnsmasq still held sockets on the addresses of honk's dae0, gone while honk started again, which the dnsmasq started again could not bind. The cause is blockd's kill, earlier in procd's order: blockd, started again, announces every mount anew (`block autofs start`), and procd's mount triggers then restart honk (`move_state`) and every Pod (orbyt-containers' restart); on the third run orbyt-sync, which a mount trigger restarts too, started at the second honk did. That stays as it is: a trigger cannot tell a mount announced again from a new mount of the disk, whose services must move onto it.

Left out, each with its reason in `NOT_KILLED`: ubusd, whose clients connect to it once (killed, rpcd's and dnsmasq's objects stay off the bus until they restart); and the one-shots, which end by design and are not started again: the sync, the Pods' apply, the health check, the trial and the seed of the random pool. Any other instance without a respawn fails.

packages 0044 gives ksmbd's server procd's respawn: killed, port 445 stayed open in the kernel and every login failed. openwrt 0064 gives the log's two readers, the file's and the remote host's, the respawn logd has. Checking 0064 with the data disk pulled out and plugged in again found the reader writing on to the filesystem that went, and never to the disk once it was back: openwrt 0065 stops the reader when the file's mount point is unmounted, and the mount starts a new one, and storage/data-disk gets the scenario "The data disk back after a removal". The new reader takes the lines logged from its start, a moment after the mount: the test logs a line each second until one is in the file (the first PR run's R4S logged its one line before the reader started). 0065 first reloaded the service on the unmount, which leaves the reader out while the mount point is not mounted. The fourth PR run's R4S found that reload too late: procd runs its triggers' commands one at a time, so the reload waited behind other services' commands, honk's and the Pods' among them, ran once the disk was back, found it mounted and kept the old reader. The unmount now runs a command of the log service's own that stops the reader whatever is mounted by then, and the mount's start, queued after it, starts a new one. The test holds procd's trigger commands from before the removal until the disk is back (`Router.triggers_held`), so that every run meets that order; in QEMU the reload failed it and the stop passes it.

### D5. Every page of the menu in a browser

Playwright (Python, `playwright` in `tests/pyproject.toml`) drives Chromium from nixpkgs, in the test environment, by its executable path and without Chromium's own sandbox, which refuses the namespace's root the tests run as. Its sync API's greenlet keeps the free-threaded interpreter's GIL off (checked with 1.65.3 and greenlet 3.5.6; uv's seven-day window held 1.66.0 back). Every page of the menu of the release r20261211 with this change's stylesheet passed at both windows with nixpkgs' Chromium 158.0.8127.107 and with Playwright's own build of 158.

The pages are the leaves of the session's menu that are satisfied, titled and drawn by a view, a template or a form. Each is opened twice, at 1280 pixels in light and at 375 in dark, and must draw its view (`#view` holds the view and no spinner), raise no uncaught error and log no error but a failed request (the status pages probe for tools that may be missing), and be no wider than the window. `orbyt_tests/device/browser.py` holds the session and the visit; the test logs in as a page does, with the router's empty password. Each visit has a page of its own, closed after it, and a browser that has ended is started again for the next visit: one page's end fails that page alone. LuCI gives each call a page makes 20 s, the board's measure; the emulated router answers an order slower (the startup page's `rc list` took 18 s in the cloud's QEMU rig and longer on the CI's R4S), so the session sets the calls' time to the draw's, 90 s, on LuCI's object as the page makes it. The router's web server has limits of its own: uhttpd gives a call 60 s (`script_timeout`) and, for a call in a batch, as LuCI sends the calls a page makes at once, it closes the connection once 30 s (`network_timeout`) have passed since it wrote the batch's previous answer. The page takes the closed connection for a request its browser aborted. The fifth PR run's R6S found this on the startup page, whose batch reads `/etc/rc.local` and then lists the init scripts: both visits failed this way. In the cloud's QEMU rig, init scripts made to list in 85 s got the same cut at 30 s. With both limits at 90 s the batch got both answers. The browser test sets both limits to the draw's while it runs, uncommitted, and restarts the web server before and after (`longer_server_calls`). On a board the list takes a few seconds, but a batch whose later call takes longer than 30 s fails this way there too. That is a fault in uhttpd itself, which this change records and does not patch. The session has Playwright's driver write the browser's own output (`DEBUG=pw:browser`), so that a failed visit shows how the browser ended. The first PR run's browser ended on the realtime connections page, on both boards, and failed the 96 visits after it: the test environment had no font. The host's fontconfig looks in the FHS's `/usr`, which holds none, and Skia's font manager aborts the browser (`SkFontMgr_FontConfigInterface.cpp` "Not implemented") on the first text it finds no font for. The test environment's profile points `FONTCONFIG_FILE` at DejaVu's fonts; DejaVu Sans Mono has Menlo's metrics, so a page's monospace is as wide as on a Mac. With them every visit passed in the test environment, two rounds over the menu.

It found four rules of the theme: a table cell breaks a long token where it must (`overflow-wrap: anywhere`); a table's head of two words takes two lines where its column is narrower (Status → Routing's eleven rule heads, on one line each in a font of Menlo's width, ran 7 pixels past a 1280-pixel window); a stacked row's buttons wrap; a value field's button wraps its value.

### D6. Every operation of the pages tested

`test_every_operation_of_the_pages_has_a_test` reads every app's grant from the feed and requires each operation of an app's backend to appear as a string in a test module that calls `page_answer`, the call a page makes. A string, not a call, so that a test may loop over operations. It needs no build.

### D7. The tests polished

One pass over every test module and the harness, to `docs/conventions.md`:

- **Time.** A wait goes through `model.poll.until`. A claim that something stays so for a while goes through its new counterpart `model.poll.holds`, which checks it throughout and fails at the first moment it ends, rather than sleeping and checking once: the sync that waits for honk and asks nothing (release/device-sync), procd answering through a slow validation (firmware/ab-upgrade), U-Boot staying at its prompt (firmware/boot-rollback). A bare sleep only paces: the gaps between connections, a window a count is taken over, a second for a new snapshot's name. `docs/conventions.md` says so.
- **Loops.** An assertion in a loop names its case where its values do not: 19 of the 61 such assertions gained a message, one became a list of the offending uses.
- **Fixtures.** A fixture that cannot set up fails with `pytest.fail` and a reason, as the harness's own do; three asserted.
- **Names.** A test's name states its claim: 18 tests named by a noun (`test_mounts`, `test_zram_swap`, …) were renamed; nothing outside their modules named them but archived changes.
- **Lint.** The new modules' long lines and doc lines, `@override` on `__str__`, `Generator` for a context manager.

## Risks / Trade-offs

- The drill takes a factory reset, a dial and a push more, about ten minutes per board under emulation; the drill job's limit (120 minutes) and system-test's `release` suite (65–71 of 150 minutes) hold it.
- A difference the fresh install shows may be one more generated value: it goes into `GENERATED` with its reason, or is fixed where it lies.
- Chromium and DejaVu's fonts join the test environment, about 400 MB from the binary cache.
