# Design

## Context

- uhttpd, LuCI's web server, has no WebSocket and no proxy. It does carry ubus: `POST /ubus` is JSON-RPC, each call checked by rpcd against the caller's LuCI session, with the session's id added as `ubus_rpc_session`, which a client cannot supply itself; and `GET /ubus/subscribe/<object>` streams the notifications of a ubus object as server-sent events, to a session whose grant names `:subscribe` on that object, given as `Authorization: Bearer <session>` (uhttpd 93b05e0). A refused subscription is answered with a JSON error, not an event stream.
- busybox's `login -f root` starts root's shell from `/etc/passwd` without a password, as a session's child (`LOGIN_SESSION_AS_CHILD`, on in OpenWrt), and exits 0 whatever the shell's status; `setsid -c` gives the shell its terminal as the controlling one. Both are on in OpenWrt's busybox.
- Windows lists a computer under Network once WS-Discovery names it and its metadata, over HTTP on port 5357, gives a name and workgroup; Finder lists an SMB server once `_smb._tcp.local` points at it by mDNS/DNS-SD. ksmbd announces neither.
- OpenWrt builds the image's Rust with its own toolchain (1.100.1, packages patch 0011); the quality shell's nixpkgs has 1.99.1.

## Decisions

### D1. One workspace, one feed package

The daemons are crates of one workspace, `crates/`: `orbyt-terminal`, `orbyt-discovery`, and `orbyt-daemon` for what both need (the system log or standard error, the stop on SIGTERM or SIGINT, a failure's report with its causes). Edition 2024, `rust-version` 1.99 (the quality shell's), the workspace's lints (clippy's pedantic group, no `unsafe`, no `unwrap`, `expect`, `panic!` or indexing outside the tests), `thiserror` for failures, `lexopt` for the command line, `Cargo.lock` committed. Async code runs on compio 0.19, on io_uring, with epoll where the kernel has no io_uring, one thread per daemon. ubus is spoken by the daemon itself, its wire format as libubox's blob and blobmsg write it, so that no C library is linked and no `unsafe` written.

`feed/utils/orbyt-daemons` copies the workspace into its build directory and builds each daemon with rust-package.mk's `cargo install --locked` into one target directory, as `orbyt-terminal` and `orbyt-discovery`. A change to `crates/` rebuilds the package (`PKG_FILE_DEPENDS`).

Alternatives: one crate with two binaries would make each package carry the other's dependencies' features; C against libubus would need no reimplementation of ubus, but neither the safety nor the async model the maintainer asked for.

### D2. The terminal page

A page of `luci-app-orbyt`, Services → Terminal, draws the terminal with xterm.js 6 and its fit addon, from npm with their hashes, which `orbyt-terminal` installs among LuCI's resources as `.js`: uhttpd serves `.mjs` with no type, and a browser runs a module only with a script's. The page links xterm.js's stylesheet for the terminal's cells; LuCI's theme draws the rest of it.

The page opens a terminal of its size, then follows it with `fetch()` of the subscription, which carries the session in its header, as `EventSource` cannot. Output comes base64-encoded with the offset where the chunk ends; the page acknowledges every 64 KiB it has drawn, and all it has drawn again at each heartbeat, so an acknowledgement lost on the way stalls the output for a heartbeat at most. Input goes in calls of at most 8 KiB, in order. The page closes the terminal with a beacon when it is left. When the stream ends with the terminal's `exit`, the page says the terminal has ended and offers a new one; when it ends without, the page offers to follow it again.

### D3. The terminal's daemon

`orbyt-terminal` registers `orbyt.terminal` with `open {rows, cols}`, `input {id, data}`, `resize {id, rows, cols}`, `ack {id, end}` and `close {id}`. `open` starts `setsid -c login -f root` on a new pseudo-terminal and registers the terminal's own object, `orbyt.terminal.<id>`, a random 128-bit id; every other call names the id and is refused unless it comes from the session that opened it. The terminal's object notifies `output {data, end}`, `exit {code}` and a heartbeat every 30 seconds, which keeps the stream open through proxies.

The daemon reads a terminal's output only while the terminal has a subscriber and less than 256 KiB of it is unacknowledged, at most 4 KiB a read, so a page that stops reading stops the shell at its next write, not the router's memory. A terminal ends when its shell exits, when it is closed, or once it has had no subscriber for 30 seconds; its shell gets a hangup, and is killed if it is still there 3 seconds later. The daemon runs at most 8 terminals and takes at most 64 KiB of input a call; procd restarts it when it ends.

The LuCI session, which rpcd checks for the app's grant, is the terminal's login: the shell is root's, as the web interface's administrator is root already (the grant to edit startup scripts or flash firmware). The terminal is served wherever the web interface is, over its scheme and certificate, through Cloudflare's tunnel too where one serves the interface; it adds no port. A session with the app's grant may subscribe to another session's terminal, whose id uhttpd's unauthenticated `/ubus/list` shows: only a root-equivalent administrator can, and the daemon refuses that session input, size and closing.

The status a terminal's `exit` carries is login's, 0 whatever the shell's: the page does not show it.

### D4. The announcer

`orbyt-discovery` announces one host on one interface, `--interface`, with `--hostname`, `--workgroup` and each `--address`. Its sockets are bound to the interface (`SO_BINDTODEVICE`, unprivileged since Linux 5.7) on ports above 1024, so it needs no privilege.

- **WS-Discovery** (3702): a Hello at start and a Bye at stop, multicast, repeated as SOAP-over-UDP repeats; ProbeMatches to a probe whose every type is `wsdp:Device` or `pub:Computer` (or none), and ResolveMatches to a resolve of the router's endpoint, unicast. The endpoint is a UUID derived from the host name, stable across restarts. Its metadata, a WS-Transfer `Get` over HTTP on 5357, names the router `<hostname>/Workgroup:<workgroup>`. Its datagrams carry a TTL of 1, which keeps them on the link.
- **mDNS/DNS-SD** (5353): `<hostname>.local` with every address, and `<Hostname>._smb._tcp.local` pointing at it on port 445. It probes its names first, takes the next free one (`-2`, ` (2)`) when another host holds one, announces its records twice, answers queries multicast or, to a legacy resolver or a unicast question, unicast, and sends a goodbye at stop.

Each repeated or answered message goes through one schedule with a bound, so a flood of queries cannot grow the daemon's memory.

Its datagram sockets take a group or an address, never every address: honk's DNS listener holds `127.0.0.1:5353`, mDNS's port, without sharing it (no `SO_REUSEADDR`), so it and a socket on every address of the port refuse each other, whichever binds second (run 49350686472: on the data disk's mount the announcer started, and honk's restart failed with `EADDRINUSE`). Each protocol's multicast socket is bound to its group, and sends from there; mDNS adds a socket on the address its multicast leaves from, found by connecting a socket to the group, where the answers to its probes, which ask for them unicast, and unicast queries come. WS-Discovery's clients send it nothing unicast.

### D5. ksmbd runs the announcer

ksmbd's init script, at the end of its start, opens one `orbyt-discovery` instance for each interface it serves (`/lib/functions/orbyt-discovery.sh`, packages patch 0057), with the interface's device and addresses, the host's name as one DNS label, and ksmbd's workgroup. A start that serves no share opens none, and ksmbd's reloads, on its interfaces' events and on the system's configuration, open them again with what changed. Each instance runs as the user `orbyt-discovery`, with no capability and `no_new_privs`, through procd's jail without namespaces (service-privileges D1).

`ksmbd-server` no longer selects wsdd2.

### D6. Rust in the quality checks

`just check` runs `rustfmt` everywhere and `clippy` with every warning an error on Linux, and `just unit-test` runs the crates' tests on Linux before the harness's; the daemons build for Linux alone, so macOS reports clippy skipped. Both use the quality shell's Rust, the workspace's minimum. cargo looks for its subcommands in `CARGO_HOME`'s `bin` before `PATH`, where rustup's proxies stand on CI's runners: the checks run the shell's `cargo-clippy` and `rustfmt` straight. The code standards' tests run both in a copy of the repository, inside `just test`'s private network: `just test` fetches the crates before it closes the network, as it syncs the tests' Python packages, and the tests' cargo stays offline.

### D7. The dependencies reviewed, one carried with a fix

Every crate comes from crates.io at the version `Cargo.lock` pins, checked by its checksum, and `docs/supply-chain/orbyt-daemons.md` reviews them: versions, publishers and public audits, advisories, `unsafe`, build scripts and licences. compio's helper crates have no outside audit; their tests under Miri found undefined behaviour in thin-cell, which every compio operation goes through. thin-cell is carried with a fix, `crates/vendor/thin-cell` built through `[patch.crates-io]`, until a release has it; the build tests fail if the copy falls out of the build. compio's unused `macros` feature is off. thin-cell 0.2.2 (2026-12-14) has the fix, from the maintainer's pull requests 13 and 14 upstream: the daemons take it from crates.io, and the copy, its patch, its checks and the requirement that carried it went before this change was archived.

Alternatives (the maintainer's choice, 2026-12-14): reporting the fault alone would leave it in every build until a release; tokio, the most audited runtime, would mean rewriting both daemons' I/O, on a runtime the maintainer did not ask for.

## Risks / Trade-offs

- A browser that cannot reach the web server's ubus endpoint, as behind a proxy that buffers responses, sees no output: the heartbeat keeps a stream that is open from timing out, not one that is buffered.
- The announcer answers on the interfaces ksmbd serves alone; a share served on more than the LAN would be announced there too.
- The workspace's dependencies come from crates.io at the build, as every Rust package of OpenWrt's does; `Cargo.lock` pins them. compio's crates are reviewed by no one else.
