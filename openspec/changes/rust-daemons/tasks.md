# Tasks

## 1. The workspace and its package (design D1, D6, D7)

- [x] 1.1 `crates/`: the workspace, its lints and `Cargo.lock`; `orbyt-daemon`.
- [x] 1.2 `feed/utils/orbyt-daemons`: both daemons from the workspace, xterm.js from npm with its hashes.
- [x] 1.3 The quality shell's Rust; `rustfmt` and `clippy` in `just check`, `rustfmt` in `just fmt`, the crates' tests in `just unit-test`, the crates fetched before `just test`'s private network; `docs/conventions.md`.
- [x] 1.4 The dependencies reviewed in `docs/supply-chain/orbyt-daemons.md`; thin-cell carried with its fix in `crates/vendor`, written up in `docs/patches.md`, and build/upstream-pinning's checks of it; compio's `macros` feature off.

  Verify: `just check` and `just unit-test` pass in the quality shell; the workspace builds for `aarch64-unknown-linux-musl` with OpenWrt's Rust 1.100.1, as the package's `cargo install --locked` does; RustSec, cargo-deny and cargo-vet's imports as the review records them; thin-cell's tests under Miri with its patch.

## 2. The terminal (design D2, D3)

- [x] 2.1 `orbyt-terminal`: ubus spoken natively, the terminals on pseudo-terminals, paced output, the ends of a terminal; its init script.
- [x] 2.2 The page in `luci-app-orbyt`: view, menu entry, grant, Simplified Chinese strings.
- [x] 2.3 ttyd and luci-app-ttyd out of the seeds; packages patches 0028, 0029, 0030, 0036, 0037 and luci patch 0005 dropped with their write-ups.

  Verify: against uhttpd, rpcd and ubusd built from the pinned sources, a session's calls and subscription work and every refusal holds; on the R4S image in QEMU, the page in LuCI, in Chromium, runs commands, a flood, colours and CJK, and says the terminal ended after `exit`, in English and Simplified Chinese.

## 3. The announcer (design D4, D5)

- [x] 3.1 `orbyt-discovery`: WS-Discovery with its metadata, mDNS/DNS-SD with probing, conflicts and goodbyes.
- [x] 3.2 `/lib/functions/orbyt-discovery.sh` and packages patch 0057, after 0044's respawn of `ksmbd.mountd` (`PKG_RELEASE` 8): ksmbd opens an instance per interface, as `orbyt-discovery`, without capabilities; wsdd2 no longer selected, packages patch 0005 dropped.
- [x] 3.3 The datagram sockets on their group and on the address the multicast leaves from, never every address, beside honk's DNS listener on `127.0.0.1:5353`.

  Verify: in a pair of network namespaces, a WS-Discovery client finds the router and its metadata, and python-zeroconf its SMB service and name, a conflict renames, garbage is ignored, and the daemon runs as `nobody` without capabilities, and answers multicast and unicast beside a listener on `127.0.0.1:5353` that started before or after it; on the R4S image in QEMU, the instance runs jailed as `orbyt-discovery` with empty capability sets and `no_new_privs`, and answers mDNS and the metadata.

## 4. Tests and documents (design D2, D3, D4, D5)

- [x] 4.1 netprobe's `terminal` client over the web server's ubus endpoint, acknowledging as the page does; `wsd`, which resolves an endpoint as Windows does, and `mdns`; `orbyt_tests.services.terminal`; unit tests of the client against a stand-in endpoint.
- [x] 4.2 A test per new or changed scenario: `tests/services/test_web_terminal.py`, `test_file_sharing.py`, `tests/firmware/test_web_pages.py`, where the check that a test calls each granted operation as a page does reads the terminal's object as well as the backends, `tests/quality/test_code_standards.py`.
- [x] 4.3 `docs/services.md`: the terminal and the announcement of the shares.

  Verify: `just check` and `just unit-test` pass; the terminal's tests pass against the R4S image in QEMU, the web server reached through QEMU's port forwards; `wsd` and `mdns` find the announcer in a pair of network namespaces.

## 5. Verification

- [ ] 5.1 CI on the branch: the check job, and every suite on both boards, the terminal's and file sharing's among them.

  Verify: every job passes, the run recorded in `docs/ci.md`.
