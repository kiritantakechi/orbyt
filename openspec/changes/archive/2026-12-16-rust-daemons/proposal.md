# Proposal

## Why

On 2026-12-14 the maintainer asked whether ttyd and wsdd2 were still worth carrying, whether they had modern replacements, and then chose to rewrite both in Rust ("我们用现代思路重写这两个容易吗，用rust。"), in a thread of their own, to the rust-style standard, with compio for whatever runs asynchronously.

- **ttyd** serves the router's shell on a port of its own, 7681, over plain HTTP, behind a login of its own. A web interface opened over HTTPS cannot frame it: the page links to it instead, unless the operator configures a second instance with the web server's certificate. It is carried by five patches (packages 0028, 0029, 0030, 0036, 0037) and one of luci-app-ttyd's (luci 0005), and links libwebsockets and libuv, which nothing else in the image needs.
- **wsdd2** announces the share to Windows alone, starts at boot whether or not the data disk is there, and its upstream repository is gone; Apple devices find nothing, as the image has no mDNS responder. It needs a patch of its own (packages 0005).

## What Changes

- **A Rust workspace**, `crates/`, built by one feed package, `orbyt-daemons`, into two packages, and checked by `just check` (rustfmt, clippy) and `just unit-test` (the crates' tests) with the quality shell's Rust.
- **orbyt-terminal** runs the router's shell on pseudo-terminals for a page of `luci-app-orbyt`, reached through the web server's own ubus endpoint with the page's LuCI session: calls for input, size and acknowledgements, and a subscription that the web server streams as server-sent events for output. No port and no login of its own: the web interface's scheme, certificate and login are the terminal's. Output is paced by the page's acknowledgements, and a terminal ends with its shell or shortly after its page.
- **The terminal page** in `luci-app-orbyt`, drawn by xterm.js 6, which `orbyt-terminal` installs among LuCI's resources.
- **orbyt-discovery** announces the router's share on the LAN to Windows by WS-Discovery and to Apple devices by mDNS/DNS-SD, unprivileged, under the router's host name and the SMB service's workgroup. ksmbd's init runs it beside the SMB service on each of the service's interfaces, so the router is announced exactly while it shares (packages 0057, which also drops `ksmbd-server`'s selection of wsdd2).
- ttyd, luci-app-ttyd and wsdd2 leave the image; packages patches 0005, 0028, 0029, 0030, 0036, 0037 and luci patch 0005 are dropped.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/web-terminal`: the terminal behind the web interface's own login, paced and ended with its page, in place of a server on a port of its own.
- `services/file-sharing`: the shares announced on the LAN, by an announcer without privileges.
- `firmware/web-pages`: the terminal's emulator stylesheet, and the terminal's daemon among the operations a page is granted.
- `quality/code-standards`: Rust formatted and linted at the quality shell's Rust.

## Impact

- New: `crates/` (workspace, `Cargo.lock`, thin-cell carried with a fix in `crates/vendor`), `docs/supply-chain/orbyt-daemons.md`, `feed/utils/orbyt-daemons`, `feed/luci/luci-app-orbyt`'s terminal view, menu entry, grant and strings, `patches/packages/0057`.
- Removed: `patches/packages/0005`, `0028`, `0029`, `0030`, `0036`, `0037`, `patches/luci/0005` and their write-ups in `docs/patches.md`; ttyd and luci-app-ttyd from `config/services.seed`.
- `flake.nix` (rustc, cargo, clippy, rustfmt in the quality shell), `scripts/check.sh`, `scripts/fmt.sh`, `scripts/unit-test.sh`, `docs/conventions.md`, `docs/services.md`.
- Tests: `tests/services/test_web_terminal.py` and `orbyt_tests.services.terminal` rewritten for the ubus terminal, netprobe's `terminal` client speaking the web server's ubus endpoint, `wsd` and PTR queries for the announcer, `tests/firmware/test_web_pages.py` for a daemon's object in an app's grant.
- CI: a feed package, patches and the seeds change, so every push to the pull request runs the full build; the check job compiles the workspace for clippy and its tests.
