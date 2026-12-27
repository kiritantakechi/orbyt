# Tasks

## 1. Boot, upgrade, health check (design D1, D2, D3, D19)

- [x] 1.1 The slot that did not boot (D1): `orbyt.ab`'s `condition()` tells a confirmed slot, one on trial and one that runs in another's place; `orbyt-slot status`, its JSON, the page and the health check's log say it, and the environment stays.
- [x] 1.2 The upgrade makes the running slot the confirmed boot slot before its first write, and writes nothing when it cannot (D1).
- [x] 1.3 The first boot of a slot writes the configuration's copy to the disk before it removes the backup from the boot partition, and leaves the backup when the copy fails or the overlay is in RAM (patch 0005); an overlay that cannot be mounted ends in the RAM overlay (patch 0077).
- [x] 1.4 The health check asks for an overlay on a disk, as the kernel has the root now, the firewall's ruleset and dnsmasq as it does for SSH and the web server, each while it is enabled (D3).
- [x] 1.5 The data disk: a set-up that fails leaves nothing mounted and nothing in `/tmp`; the daily snapshot job's output goes to the system log.
- [x] 1.6 `orbyt-sync` keeps the current release whatever dates the others have, and leaves no temporary file outside `.incoming` and `.verified`.
- [x] 1.7 The image's cron jobs leave a cron that an administrator disabled disabled.
- [x] 1.8 An oops is a panic once the sysctls are set (D19), and `docs/kernel.md` says after how long a panic restarts the router.
- [x] 1.9 The specs name the data disk's subvolumes as they are, and the sync's wait for either backend's datapath.

  Verify: `just check`, `just unit-test`; in CI, the suites `ab-upgrade`, `ab-slots`, `boot-rollback`, `storage` and `sync` on both boards. Seen on the host, 2026-12-24: `79_move_config` under busybox with a full overlay, a write error, an overlay in RAM, no backup and a partition that cannot be mounted; fstools' `mount_overlay()` in a mount namespace on a device whose F2FS cannot be mounted (`docs/patches.md`).

## 2. NAT, DNS and the proxy's services (design D4, D5, D6, D7, D8, D18)

- [x] 2.1 `orbyt-run`: a daemon as its wrapper's child, for sing-box-start and einat-start: signals passed on, a time limit on the end, what the wrapper set up removed however the daemon ends.
- [x] 2.2 einat: a table of its own past the masquerade while it runs, by device; a patch that ends it when it cannot attach; respawned without end; its health check asks only while it starts at boot; the page's sentence for an einat that is not attached.
- [x] 2.3 dnsmasq (openwrt patch 0080): an ICMP error is the server's refusal, and the last server's refusal reaches the client under `strictorder`; the tests' DNS probe asks once.
- [x] 2.4 sing-box patches: a failed exchange answered with SERVFAIL, a failed rule-set update retried within a minute; the package's empty rule-set, `/usr/share/sing-box/empty.srs`.
- [x] 2.5 The backends' service: respawned without end, a stop that returns once the backend is gone, a reload that reaches the backend, one that procd is about to start again too, only with a changed configuration, a refused configuration that leaves it running; health checks for the proxy's backend alone.
- [x] 2.6 sing-box: the LAN side's Multipath TCP option taken off before its table.
- [x] 2.7 qosify (openwrt patch 0034): the ingress classifier under `clsact` while the ingress is shaped.
- [x] 2.8 The firewall's stop (openwrt patch 0081) takes its own table alone, and einat's health check asks for einat's.
- [x] 2.9 procd (openwrt patch 0083) tells the firewall of a rule that an instance loses as it restarts.

  Verify: `just check`, `just unit-test`; in CI, `tests/build/test_upstream_pinning.py` and the network suites (nat, dns, qos, tc-hook-order, transparent-proxy, proxy-engine) on both boards, with each backend.

## 3. The proxy's engine (design D4, D7, D9, D10)

- [x] 3.1 `orbyt-daemon`: an entry for a command, without a runtime, beside a daemon's; `orbyt-proxy` runs by it.
- [x] 3.2 The fetch: one deadline for its lookups, redirects and reads, an interrupted wait goes on, a late answer counts, a truncated one is asked for over TCP, both address families; redirects joined as RFC 3986 has it; an answer that ends early refused.
- [x] 3.3 Share links: a closed list of schemes, each part parsed as the node is rendered (Shadowsocks, REALITY and the stream of a V2Ray link alike for both backends), a node with one that a backend refuses left out with the reason; `src/testing/links.toml`, a corpus that the renderers' test and the router's own checks read.
- [x] 3.4 honk: one node for links that differ in their names alone; a patch that keeps the first of nodes that dial alike; a group that nothing is left for has no node.
- [x] 3.5 sing-box: a group's idle time not below its interval, a resolver for a DNS server given by its name, the package's empty rule-set as each remote one's start.
- [x] 3.6 The model's check refuses what one of the backends would, by its key.
- [x] 3.7 The switch hands over to a state, from whichever backends are on; an update has the service reload every time.
- [x] 3.8 No lock between two renderings: a temporary file for each, a killed run's removed by the next; honk's directory made of its configuration alone.
- [x] 3.9 `docs/ops.md`: what each backend leaves out, `[dns] prefer`, a fetch and a switch; `docs/patches.md`.

  Verify: `cargo test`, `cargo clippy --all-targets` and `cargo fmt --check` in `crates/`; `just check`, `just unit-test`; on x86_64, the corpus passes sing-box 1.14.11's check and that of honk 0.1.0-beta.8 with its patches; in CI, `tests/build/test_upstream_pinning.py` and `tests/network/proxy_engine` with each backend.

## 4. Configuration push and containers (design D11, D12, D13)

- [x] 4.1 The push detached on the router, under a lock: `receive.sh` takes the upload, `push.uc` pushes, is followed and is left; `config-push.sh` follows it over connections of its own, and to another address with `--new-host`.
- [x] 4.2 What a service had recorded with what it had not, on the disk until its push is over: a push that is cut short is undone as the router boots, or by the next; a uci service's packages alone saved and put back, every file by a rename.
- [x] 4.3 A share user and a Pod gone from the repository removed; a service that a template switches off may stop.
- [x] 4.4 The check of the Pods' disk, the share users' names and the web interface's uncommitted changes before anything changes; `uci batch` refused at its first message.
- [x] 4.5 `orbyt-containers`: images first, a record that never describes a Pod being replaced, `apply` for a push and `serve` for the service, which stops between two commands of podman's and before the Pods do; podman's network file in the package.
- [x] 4.6 The network's push told to every service; Tailscale's route from the router's LAN; share passwords with their blanks; `/etc/orbyt-config` for root alone.
- [x] 4.7 The skeleton's templates and `docs/ops.md`: a list made anew, a section removed, a push that moves the router.

  Verify: `just check`, `just unit-test` (`tests/unit/test_config_push.py`, `tests/unit/test_containers.py`: both halves against a stand-in of the router); `tests/ops/config_push`, `tests/services/containers` in CI.

## 5. Daemons and web interface (design D14, D15, D16)

- [x] 5.1 The terminal: `ping` says where the output is and the page acknowledges it once drawn, input in base64, one state for the shell and its terminal, and an argument that cannot be read costs its call alone; base64 in `orbyt-daemon`, for the proxy too.
- [x] 5.2 The announcer: a request's length checked before it is added, IPv4 and unique local addresses alone, the instance's device named, the mDNS name kept unless defended, and each protocol started again by itself when it fails; both daemons' standard error in the log.
- [x] 5.3 The theme on a phone: a button stays within its card and shows its whole label; `tests/orbyt_tests/device/browser.py` looks for that on every page of the menu.
- [x] 5.4 `orbyt-update`: one at a time, until the router goes down, also where procd leaves its request unanswered; an image checked without a copy in memory, and none left of one refused.
- [x] 5.5 The pages: each backend's calls in processes beside rpcd (`served()`), one run for calls that ask the same; a page drawn before its state, which says when it cannot be read; an upgrade that runs shown, and refusing another; a reboot known by the session it ends; `docs/conventions.md`, `docs/services.md`, `docs/release-flow.md`.
- [x] 5.6 `docs/supply-chain/orbyt-daemons.md` for every crate of `crates/Cargo.lock`, the proxy's too, held to the lockfile by `tests/unit/test_shared_facts.py`.

  Verify: `just check`; `just unit-test`; the browser's tests against the pages with a mocked router; in CI, the suites `web`, `sync`, `storage`, `containers`, `network` and each backend's `engine` and `services`, which call the pages' backends, on both boards.

## 6. Carried patches (design D17)

- [x] 6.1 ksmbd's service resets the server only for a new configuration, stops it through procd, names the devices of its interfaces whether they are up or not, and sets its triggers before it looks at the mount points (packages 0001 and 0061, `procd_set_triggers` of patch 0078).
- [x] 6.2 A mapping is deleted from the UPnP page by its protocol and external port (luci 0006), miniupnpd removes the lease of the port itself alone (packages 0062), and its firewall include leaves the restart to procd (packages 0034).
- [x] 6.3 The log service sets its triggers before it looks at its mount point (patches 0008 and 0078), and uhttpd keeps a certificate that came while it made its own (patch 0079).
- [x] 6.4 The state of an issuance that failed goes with the next that fails (packages 0063).
- [x] 6.5 The series holds what it needs: a hunk of procd's left U-Boot's patch 0003; logd's patch 0024, whose code the image does not run, is dropped; the repairs of crun and podman come after the updates they are written against (packages 0058 to 0060).

  Verify: `just patch` applies the series, and the crun and podman packages it makes are those of before but for their `PKG_RELEASE`. In CI, on both boards: `tests/services/file_sharing`, where a copy goes on through a change of the router's configuration and the shares still come and go with the disk, and `tests/network/test_port_mapping.py`, where the page's deletion takes the mapping named and a renewed port leaves its neighbors' leases. Seen on the host with procd and ubusd, 2026-12-24 (`docs/patches.md`).

## 7. Build, release and tests (design D20)

- [x] 7.1 A publish that has begun finishes: `runs-cancel` in the build workflow's `supersede` job, in place of the branches' concurrency group; `release-publish` removes the draft of a try cut short and leaves a Release that is there; the manifest's `commit_date`, which the tag names.
- [x] 7.2 `release-sign` signs what the manifest names, the indexes and the upgrade image, and stops at an upgrade image without metadata; the signed manifest vouches for the factory image, which `docs/install.md` has checked before it is written.
- [x] 7.3 `nix/openwrt-tools.json`: the pins of the tools the host takes from OpenWrt, apk with the tree's patches among them, held to the tree's packages.
- [x] 7.4 `pin-audit` reads npm's registry and OpenWrt's packages of those tools; Dependabot proposes the crates; `docs/upstream-lock.md`.
- [x] 7.5 `build.sh` fails on an empty kernel module of the image and leaves the others out of the repository: the library module `kmods`.
- [x] 7.6 The download cache's key covers every file that names a source, and only a build that passed saves the cache; `just download`, which fetched a part of the sources, goes.
- [x] 7.7 The action `uv-cache` builds the tests' environment where it finds no cache, and saves it before the job goes on.
- [x] 7.8 The host stage's emulator brings the tests' signing tools too, whose sources every system test job fetched: `own` in `nix/test-tools.nix`.
- [x] 7.9 The check `gitleaks` fails when it could not scan every file or the whole history.
- [x] 7.10 `upstream-bump` moves the lock once every source is read, or not at all.
- [x] 7.11 No test holds only at its place: those of `release/device-sync` and `services/vpn` that did are in modules of their own, and elsewhere a fixture records what the module began with, clears what the test before left, or takes back what the test changed.
- [x] 7.12 `--reversed` runs each module's tests last to first, as the weekly run does; those that keep the router run after a module's others in every run; the register of scenarios verified elsewhere says what verifies them now.
- [x] 7.13 `just check paths`: every file that a document, a spec or that register names is there; the stale names in `docs/patches.md`.
- [x] 7.14 The shared flags' tests read a package's own flags too, and a repeated push is held to every service the first one pushed.
- [x] 7.15 What fails or is cut short in the harness leaves nothing behind: an emulator's preparation, a session of the ISP's that ends as it is listed, the uploads' rate.
- [x] 7.16 One definition each of what several test modules repeated, and the comments that named what is gone.

  Verify: `just check`; `just unit-test`; `tests/build`, `tests/release` and `tests/quality` in CI's suites, on both boards.

## 8. Verification

- [x] 8.1 CI on the branch: every suite on both boards, both drills.

  Seen: build 51768304210 on c3bb5cf (2026-12-25), every suite and both drills, each job on its first attempt; and with task 3.8, which came after it, build 51908352068 on 3d7fb82 (2026-12-26), every suite and both drills. One job of that one passed on its second attempt: `ab-upgrade` on the R6S, whose runner had not reached Nix's binary cache.
