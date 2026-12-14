# orbyt-daemons: review of the crates and xterm.js

Reviewed: 2026-12-14, for rust-daemons (D7), on the maintainer's ask to confirm that every dependency is current and backed by someone trustworthy ("保证安全不小作坊就行"). It covers the crates `orbyt-terminal` and `orbyt-discovery` are built with, as `crates/Cargo.lock` pins them, and xterm.js, which `orbyt-terminal` installs for LuCI's terminal page. The workspace's own crates forbid `unsafe` code.

## What the build takes

| Input | Source | Pin |
|---|---|---|
| The workspace's crates | crates.io, `crates/Cargo.lock` | 89 crates, a sha256 each |
| thin-cell 0.2.1 | `crates/vendor/thin-cell`: the published crate with a fix | the repository; the patch beside it |
| @xterm/xterm 6.0.0, @xterm/addon-fit 0.11.0 | registry.npmjs.org tarballs | `HASH` in `feed/utils/orbyt-daemons/Makefile` |

- **Every crates.io package carries a checksum.** Cargo.lock (version 4) lists 93 packages: 89 from crates.io, each with a sha256 `checksum`, the 3 workspace crates and thin-cell's copy; no git source. OpenWrt's `rust-package.mk` builds each daemon with `cargo install --locked` (`RUST_PKG_LOCKED` defaults to 1), so Cargo refuses a lockfile change and checks every crate it downloads against its checksum.
- **What the build compiles.** `cargo tree --locked -e normal,build` gives the same 63 crates for `aarch64-unknown-linux-musl` and `x86_64-unknown-linux-musl`. 54 are linked into the daemons; 9 run only on the build host, as procedural macros or build-script helpers: syn, quote, proc-macro2, unicode-ident, thiserror-impl, futures-macro, pastey, cfg_aliases and version_check. The lockfile's other 27 entries are for other systems (Windows, Hermit, errno where rustix goes through libc) and the test-only dependencies of compio's crates (loom and its tree), never built for the router.
- **compio's `macros` feature is off.** The daemons start their runtime with `Runtime::new()` and `block_on`, not `#[compio::main]`; the feature took 13 more build-host crates (compio-macros, darling and its two parts, ident_case, strsim, proc-macro-crate, toml_edit, toml_parser, toml_datetime, winnow, indexmap, hashbrown, equivalent).

## Versions

On 2026-12-14 every crate of the 63 is the newest stable release on crates.io (its API), except three that the crate depending on them holds back:

| Crate | Ours | Newest | Held by |
|---|---|---|---|
| nix | 0.31.4 | 0.32.0 | compio-signal 0.10.1 (`0.31.1`, Unix only) |
| spin | 0.9.9 | 0.12.3 | flume 0.12.0 (`0.9.8`) |
| lock_api | 0.4.14 | 0.5.0 | spin 0.9.9 |

None of the three has an advisory at our version. xterm.js 6.0.0 and addon-fit 0.11.0 are the `latest` tags (2025-12-22).

## Who publishes them

Owners are crates.io's. Audits are cargo-vet 0.10.5's, with the audit sets of the nine organisations in its registry (Mozilla, Google, Bytecode Alliance, ISRG, Zcash, Embark Studios, Ariel OS, Actix, Fermyon), fetched 2026-12-14. A trusted publisher is one that at least one of them trusts for every version it publishes.

| Standing | Crates |
|---|---|
| Audited `safe-to-deploy` at our version | cfg_aliases, futures-channel, futures-core, futures-io, futures-macro, futures-sink, pastey, quote |
| The Rust project | cfg-if, libc, log, socket2 (trusted publishers); futures-task, futures-util (older versions audited) |
| Trusted publishers | dtolnay: syn, proc-macro2, unicode-ident, thiserror, thiserror-impl; BurntSushi: memchr; Amanieu: lock_api, scopeguard; sunfishcode (Bytecode Alliance): rustix, linux-raw-sys; seanmonstar: httparse; alexcrichton: scoped-tls; Darksonn (tokio): bytes, slab; cuviper: either |
| Established projects, older versions audited | arrayvec, bitflags, crossbeam-queue, once_cell, pin-project-lite, smallvec, spin, tracing, tracing-core, version_check |
| Established projects, no audit | crossbeam-utils (crossbeam-rs), event-listener and polling (smol-rs), io-uring (tokio-rs), nix (nix-rust), quick-xml (three maintainers, about 220 million downloads in 90 days) |
| One maintainer, in wide use | lexopt (ripgrep 16's argument parser), flume (zesterer, co-owned by rust-bus), slotmap (orlp) |
| compio and its own crates | compio, compio-buf, compio-driver, compio-executor, compio-io, compio-log, compio-net, compio-process, compio-runtime, compio-signal and compio-send-wrapper (published by Berrysoft); synchrony and thin-cell (compio-rs, published by George-Miao); local-event and mod_use (George-Miao) |

compio is the runtime the maintainer chose. It is the one part of the tree that no audit set covers and that two people publish: 15 crates, about 40,000 lines with Windows' code. Apache Iggy's server builds on the same compio 0.19.2 (apache/iggy's `Cargo.toml` on master, 2026-12-14), and 178 crates on crates.io depend on it.

## Known advisories

- **RustSec:** cargo-audit 0.23.0 against rustsec/advisory-db at `65a1036c` (2026-12-14) matches none of the lockfile's crates, unmaintained, unsound and yanked entries included. cargo-deny 0.22.3 passes `advisories` (unmaintained ones too), `licenses`, `bans` (one version of each crate) and `sources` (crates.io only), with the settings under [Re-check on upgrade](#re-check-on-upgrade).
- **Fixed in our versions:** quick-xml's RUSTSEC-2026-0194 and RUSTSEC-2026-0195 (quadratic time on duplicate attributes, and unbounded namespace declarations in `NsReader`; fixed in 0.41.0), spin's RUSTSEC-2023-0031 (0.9.8) and nix's RUSTSEC-2021-0119 (0.23.0). orbyt-discovery parses WS-Discovery with `NsReader`, from datagrams of at most 9,000 bytes and metadata requests of at most 64 KiB.
- **npm:** the registry's advisory endpoint has none for @xterm/xterm 6.0.0 or @xterm/addon-fit 0.11.0.
- OSV was not queried: api.osv.dev is outside the review's network.

## Unsafe code

Every `unsafe` the daemons run is in dependencies; most of it is in system bindings (linux-raw-sys, rustix, libc, nix, io-uring, socket2) and compio-driver. compio's helper crates, which nothing else vouches for, ran their published tests under Miri (nightly 2026-12-13):

| Crate | Under Miri |
|---|---|
| thin-cell 0.2.1 | undefined behaviour, carried with a fix (below) |
| compio-send-wrapper 0.7.2 | 16 tests pass; Miri reports leaks only from a test that panics on purpose |
| synchrony 0.1.9 | its 4 tests cover only `atomic`; `bilock`, `waker_slot`, `async_flag` and `event`, which compio enables, have no tests in the crate |
| local-event 0.1.3, mod_use 0.2.3 | no `unsafe` |

**thin-cell.** `ThinCell<dyn Trait>` keeps a vtable pointer as a `usize` and rebuilds the wide pointer from it, without the pointer's provenance: undefined behaviour, which Miri reports at the first borrow. compio-driver keeps every operation in a `ThinCell<RawOp<dyn Carry>>`, so both daemons take that path on each I/O. It depends on no input and today's compilers emit the intended code, but nothing obliges them to. The maintainer chose to carry the fix until a release has it (2026-12-14): `crates/vendor/thin-cell` is the published crate with `crates/vendor/thin-cell.patch` applied, and `[patch.crates-io]` builds it; the write-up is in `docs/patches.md`. thin-cell's multi-threaded flavour also fails under Miri, in a guard that releases its lock while it still holds `&mut T`; compio does not use that flavour.

## Build scripts and binaries

11 crates of the set have a build script: compio-driver, crossbeam-utils, httparse, io-uring, libc, nix, proc-macro2, quote, rustix, slotmap and thiserror. They ask `rustc` for its version or set `cfg` names; libc's also runs `freebsd-version` or `emcc`, for those targets only. None downloads anything. No crate of the set ships a prebuilt object or library. xterm.js has no dependencies and is installed as published, without a build step.

## Licences

From each crate's `license` field, checked by cargo-deny against the allow-list below: MIT or Apache-2.0 or either (58), `Unlicense OR MIT` (memchr), Zlib (slotmap), `Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT` (rustix, linux-raw-sys), and `(MIT OR Apache-2.0) AND Unicode-3.0` (unicode-ident, build host only). xterm.js and addon-fit are MIT, and xterm.js's LICENSE is installed beside it. All are compatible with the package's `GPL-2.0-only MIT`. The packages install no notices for the crates, as no Rust package of OpenWrt's does.

## Conclusion

**Accepted, with conditions.** Every crate is pinned by checksum and built `--locked`, and each is the newest release its dependents allow; RustSec, cargo-deny and npm's database report nothing; the licences are permissive; no build script downloads anything and no prebuilt code is linked. 45 of the 63 crates come from the Rust project, from publishers the main audit sets trust, or from established projects; lexopt, flume and slotmap have one maintainer each and wide use. compio's 15 crates have no outside audit, and the one fault their tests found under Miri is fixed here.

Conditions:
1. **Build only from the lockfile:** keep `--locked` (never `RUST_PKG_LOCKED:=0`), and change `Cargo.lock` only in a pull request that repeats the checks below.
2. **Drop thin-cell's copy once a release has the fix:** the build tests fail if a compio update leaves the copy unused (build/upstream-pinning); then check the new thin-cell under Miri before deleting `crates/vendor/thin-cell` and its patch. The patch is meant for upstream, not submitted.
3. **Re-review on every lockfile change** (below).

## Re-check on upgrade

1. **Sources:** every crates.io package has a `checksum`; no git source or other registry (`cargo deny check sources`).
2. **The set:** `cargo tree --locked -e normal,build` for both musl targets; for each crate new to it, its publisher and audit standing as above (`cargo vet` with the registry's imports, `cargo vet suggest`).
3. **Advisories and licences:** in `crates/`, `cargo audit` and `cargo deny check advisories licenses bans sources` with this `deny.toml`:

   ```toml
   [graph]
   targets = ["aarch64-unknown-linux-musl", "x86_64-unknown-linux-musl"]
   [advisories]
   unmaintained = "all"
   yanked = "deny"
   [licenses]
   allow = ["MIT", "Apache-2.0", "Apache-2.0 WITH LLVM-exception", "Unlicense", "Zlib", "Unicode-3.0"]
   [licenses.private]
   ignore = true
   [bans]
   multiple-versions = "warn"
   wildcards = "deny"
   allow-wildcard-paths = true
   [sources]
   unknown-registry = "deny"
   unknown-git = "deny"
   ```

4. **Build scripts:** new or changed ones download nothing and run nothing but `rustc`; no prebuilt objects.
5. **compio's crates:** a new compio, synchrony or thin-cell runs its tests under Miri (`cargo +nightly miri test`); thin-cell's `test_cast_back` must pass.
6. **thin-cell's copy:** the published crate's sha256 equals the crates.io index's (`a9d3c47fea6e344ef1ac01be266c27945ec30ae8049c3292c897f0878de5c784` for 0.2.1), and the copy is its `Cargo.toml`, `LICENSE`, `README.md`, `src` and `tests` with the patch applied, nothing else.
7. **xterm.js:** a new version's sha256 from the tarball the registry serves, and npm's advisories for it.

## Not verified

- **No line-by-line reading:** `unsafe` was counted in every crate and read only in thin-cell and synchrony.
- **Miri ran only the helper crates' published tests;** compio's own crates were not run under it (Miri has no io_uring), and synchrony's untested parts were read, not run.
- **The crates were not compared with their git tags;** crates.io's packages are what the build takes.
- **cargo-vet's audits** were taken as the organisations published them.
- **Licences** were read from manifest fields, not from the licence texts.
