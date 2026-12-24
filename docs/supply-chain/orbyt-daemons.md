# orbyt-daemons: review of the crates and xterm.js

Reviewed: 2026-12-24, on the maintainer's ask that every dependency be current and backed by someone trustworthy ("保证安全不小作坊就行"). It covers every crate that `crates/Cargo.lock` pins for `orbyt-terminal`, `orbyt-discovery` and `orbyt-proxy`, and xterm.js, which `orbyt-terminal` installs for LuCI's terminal page. The workspace's own crates forbid `unsafe` code.

Reviewed lockfile: `crates/Cargo.lock`, sha256 `5965f9c0781914cc2cd9f09b52ab3e5dfc2e69b0eef3bdefec94c205f5f821bc`. `just unit-test` fails once the file is another, until the checks [below](#re-check-on-upgrade) are repeated on it and this line names it.

## What the build takes

| Input | Source | Pin |
|---|---|---|
| The workspace's crates | crates.io, `crates/Cargo.lock` | 119 crates, a sha256 each |
| @xterm/xterm 6.0.0, @xterm/addon-fit 0.11.0 | registry.npmjs.org tarballs | `HASH` in `feed/utils/orbyt-daemons/Makefile` |

- **Every crates.io package carries a checksum.** Cargo.lock (version 4) lists 123 packages: 119 from crates.io, each with a sha256 `checksum`, and the 4 workspace crates; no git source. The recipe builds each binary with `cargo install --locked` (`feed/devel/cargo.mk`), so Cargo refuses a lockfile change and checks every crate it downloads against its checksum.
- **What the build compiles.** `cargo tree --locked -e normal,build` gives the same 90 crates for `aarch64-unknown-linux-musl` and `x86_64-unknown-linux-musl`. 77 are linked into the binaries; 13 run only on the build host, as procedural macros or build-script helpers: syn, quote, proc-macro2, unicode-ident, thiserror-impl, serde_derive, futures-macro, pastey, cfg_aliases, version_check, cc, find-msvc-tools and shlex. The lockfile's other 29 entries are for other systems (Windows, WASI, Hermit, errno where rustix goes through libc) and the test-only dependencies of compio's crates (loom and its tree), never built for the router.
- **27 of the 90 are `orbyt-proxy`'s alone**, which reads the model (toml, serde, serde_json), matches node names (regex) and fetches subscriptions over TLS (rustls with ring). It trusts the CAs of the router's own bundle, so no crate brings any.
- **compio's `macros` feature is off.** The daemons start their runtime with `Runtime::new()` and `block_on`, not `#[compio::main]`, whose feature takes a dozen more build-host crates.

## Versions

On 2026-12-24, by crates.io's API, none is yanked, and what is not the newest stable release is one of two kinds. What a dependent or the workspace's own requirement holds back:

| Crate | Ours | Newest | Held by |
|---|---|---|---|
| getrandom | 0.2.17 | 0.4.4 | ring 0.17.14 |
| lock_api | 0.4.14 | 0.5.0 | spin 0.9.9 |
| nix | 0.31.4 | 0.32.0 | compio-signal 0.10.1 (Unix only) |
| quick-xml | 0.42.0 | 0.43.0 | the workspace |
| spin | 0.9.9 | 0.12.3 | flume 0.12.0 |
| toml | 0.9.12 | 1.2.3 | the workspace |
| toml_datetime | 0.7.5 | 1.1.3 | toml 0.9.12 |
| winnow | 0.7.15 | 1.0.5 | toml 0.9.12, beside the 1.0.5 of toml_parser |

A compatible release that the next bump takes: compio-buf 0.8.4, compio-driver 0.12.8, compio-executor 0.1.5, compio-io 0.10.3, compio-net 0.12.6, compio-runtime 0.12.7, libc 0.2.192, rustix 1.1.7, smallvec 1.16.7, thiserror and thiserror-impl 2.0.24, tracing 0.1.45.

None of them has an advisory at our version. xterm.js 6.0.0 and addon-fit 0.11.0 are the `latest` tags.

## Who publishes them

Owners are crates.io's. Audits are cargo-vet 0.10.4's, with the audit sets of the nine organisations in its registry (Mozilla, Google, Bytecode Alliance, ISRG, Zcash, Embark Studios, Ariel OS, Actix, Fermyon), fetched 2026-12-24. A trusted publisher is one that at least one of them trusts for the versions it publishes, of this crate or of another.

| Standing | Crates |
|---|---|
| Audited `safe-to-deploy` at our version | cfg_aliases, futures-channel, futures-core, futures-io, futures-macro, futures-sink, pastey, quote, shlex, subtle, toml_datetime, untrusted |
| The Rust project | cc, cfg-if, find-msvc-tools, libc, log, regex, regex-automata, regex-syntax, socket2; futures-task, futures-util (older versions audited) |
| Trusted publishers | dtolnay: itoa, proc-macro2, serde, serde_core, serde_derive, serde_json, syn, thiserror, thiserror-impl, unicode-ident, zmij; BurntSushi: aho-corasick, memchr; epage (toml-rs): serde_spanned, toml, toml_parser, winnow (both); ctz (rustls): rustls, rustls-pki-types; Amanieu: lock_api, scopeguard; sunfishcode (Bytecode Alliance): linux-raw-sys, rustix; seanmonstar: httparse; alexcrichton: scoped-tls; Darksonn (tokio): bytes, slab; cuviper: either |
| Established projects, older versions audited | arrayvec, bitflags, crossbeam-queue, getrandom (rust-random), once_cell, pin-project-lite, ring, rustls-webpki (rustls), smallvec, spin, tracing, tracing-core, version_check, zeroize (RustCrypto) |
| Established projects, no audit | crossbeam-utils (crossbeam-rs), event-listener and polling (smol-rs), io-uring (tokio-rs), nix (nix-rust), quick-xml (three maintainers) |
| One maintainer, in wide use | lexopt (ripgrep's argument parser), flume (zesterer), slotmap (orlp) |
| compio and its own crates | compio, compio-buf, compio-driver, compio-executor, compio-io, compio-log, compio-net, compio-process, compio-runtime, compio-signal and compio-send-wrapper (published by Berrysoft); synchrony and thin-cell (compio-rs, published by George-Miao); local-event and mod_use (George-Miao) |

- **ring** is BoringSSL's cryptography under a Rust interface, owned by Brian Smith alone. Mozilla trusts 0.17.11, which ctz of rustls published, and audited the change from it to 0.17.14, our version. rustls deprecates its use for want of a post-quantum key exchange; aws-lc-rs, which rustls prefers, builds its C with cmake for every target (proxy-engine D4).
- **compio** is the runtime the maintainer chose. It is the one part of the tree that no audit set covers and that two people publish: 15 crates, about 40,000 lines with Windows' code. Apache Iggy's server builds on compio 0.19 (apache/iggy's `Cargo.toml` on master, 2026-12-14), and 178 crates on crates.io depended on it then.

## Known advisories

- **RustSec:** cargo-audit 0.22.2 against rustsec/advisory-db at `bc59f0e1` (2026-12-24) matches none of the lockfile's crates, unmaintained, unsound and yanked entries included. cargo-deny 0.21.0 passes `advisories` (unmaintained ones too), `licenses`, `bans` (one version of each crate, but winnow) and `sources` (crates.io only), with the settings under [Re-check on upgrade](#re-check-on-upgrade).
- **Fixed in our versions,** where untrusted input reaches them: quick-xml's RUSTSEC-2026-0194 and RUSTSEC-2026-0195 (quadratic time on duplicate attributes, and unbounded namespace declarations in `NsReader`; fixed in 0.41.0), as orbyt-discovery parses WS-Discovery with `NsReader`, from datagrams of at most 9,000 bytes and metadata requests of at most 64 KiB; rustls's RUSTSEC-2026-0285 and RUSTSEC-2026-0346 to 0349 (0.23.46) and rustls-webpki's RUSTSEC-2026-0098, 0099 and 0382 (0.103.16), as orbyt-proxy fetches subscriptions; serde_json's RUSTSEC-2026-0650 (a stack overflow on nested values, 1.0.157), as it parses the links they hold; ring's RUSTSEC-2025-0009 (0.17.12).
- **npm:** the registry's advisory endpoint has none for @xterm/xterm 6.0.0 or @xterm/addon-fit 0.11.0.
- OSV was not queried: api.osv.dev is outside the review's network.

## Unsafe code

Every `unsafe` the binaries run is in dependencies; most of it is in system bindings (linux-raw-sys, rustix, libc, nix, io-uring, socket2), compio-driver, and the C and assembly of ring. rustls and toml forbid it, and toml_parser as we build it. compio's helper crates, which nothing else vouches for, ran their published tests under Miri (nightly 2026-12-13):

| Crate | Under Miri |
|---|---|
| thin-cell 0.2.2 | its 37 unit tests, 13 doc tests, and the 22 of tests/unsync.rs and 121 of tests/sync.rs pass, `test_cast_back` among them (nightly 2026-12-15); 0.2.1 had undefined behaviour (below) |
| compio-send-wrapper 0.7.2 | 16 tests pass; Miri reports leaks only from a test that panics on purpose |
| synchrony 0.1.9 | its 4 tests cover only `atomic`; `bilock`, `waker_slot`, `async_flag` and `event`, which compio enables, have no tests in the crate |
| local-event 0.1.3, mod_use 0.2.3 | no `unsafe` |

**thin-cell.** 0.2.1's `ThinCell<dyn Trait>` kept a vtable pointer as a `usize` and rebuilt the wide pointer from it, without the pointer's provenance: undefined behaviour, which Miri reported at the first borrow. compio-driver keeps every operation in a `ThinCell<RawOp<dyn Carry>>`, so both daemons took that path on each I/O. The maintainer carried a fix from 2026-12-14 and sent it upstream with a second, for the multi-threaded flavour's guard, which released its lock while it still held `&mut T` (compio-rs/thin-cell pull requests 13 and 14). thin-cell 0.2.2, published by George-Miao the same day from commit `33e1656`, is 0.2.1 with both, Miri in its CI, and synchrony's bounds moved to 0.1.8; its sha256, `f2036388a5cdd9853ca295ef7a85c77ddfcba3057e604c779519c1fe91090e7f`, is the index's, and the daemons take it from crates.io since 2026-12-16.

## Build scripts and binaries

17 crates of the set have a build script: compio-driver, crossbeam-utils, httparse, io-uring, libc, nix, proc-macro2, quote, ring, rustix, rustls, serde, serde_core, serde_json, slotmap, thiserror and zmij. They ask `rustc` for its version or set `cfg` names; libc's also runs `freebsd-version` or `emcc`, for those targets only. ring's compiles its C and its assembly, generated before publishing (`pregenerated/`), with the target's compiler; it is the one crate that ships objects, 17 for Windows, which no other target links. None downloads anything. xterm.js has no dependencies and is installed as published, without a build step.

## Licences

From each crate's `license` field, checked by cargo-deny against the allow-list below: MIT or Apache-2.0 or either (79), `Unlicense OR MIT` (aho-corasick, memchr), `Apache-2.0 OR ISC OR MIT` (rustls), ISC (rustls-webpki, untrusted), BSD-3-Clause (subtle), Zlib (slotmap), `Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT` (rustix, linux-raw-sys), `(MIT OR Apache-2.0) AND Unicode-3.0` (unicode-ident, build host only), and `Apache-2.0 AND ISC` (ring). xterm.js and addon-fit are MIT, and xterm.js's LICENSE is installed beside it. The packages install no notices for the crates, as no Rust package of OpenWrt's does.

**ring's does not fit ours.** Its code from BoringSSL is under Apache-2.0 alone, which the FSF holds incompatible with version 2 of the GPL and compatible with version 3. `crates/Cargo.toml` and the package say `GPL-2.0-only`; the README puts `crates/` under `GPL-3.0-only`, with everything but the firmware's directories. All the others fit either.

## Conclusion

**Accepted, with conditions.** Every crate is pinned by checksum and built `--locked`; RustSec, cargo-deny and npm's database report nothing; no build script downloads anything and no prebuilt code is linked. 72 of the 90 crates come from the Rust project, from publishers the main audit sets trust, or from established projects; lexopt, flume and slotmap have one maintainer each and wide use. compio's 15 crates have no outside audit, and the one fault their tests found under Miri is fixed in thin-cell 0.2.2. The licences are permissive.

Conditions:
1. **Build only from the lockfile:** keep `--locked` (`feed/devel/cargo.mk`), and change `Cargo.lock` only in a pull request that repeats the checks below.
2. **Re-review on every lockfile change** (below).
3. **One licence for `crates/`,** the maintainer's to choose: `GPL-3.0-only` as the README has it, or another that ring's allows, in `crates/Cargo.toml` and the package's `PKG_LICENSE` alike.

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
   allow = ["MIT", "Apache-2.0", "Apache-2.0 WITH LLVM-exception", "BSD-3-Clause", "ISC", "Unlicense", "Zlib", "Unicode-3.0"]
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

4. **Build scripts:** new or changed ones download nothing and run nothing but the compilers; no prebuilt object is linked.
5. **compio's crates:** a new compio, synchrony or thin-cell runs its tests under Miri (`cargo +nightly miri test`); thin-cell's `test_cast_back` must pass.
6. **xterm.js:** a new version's sha256 from the tarball the registry serves, and npm's advisories for it.
7. **The reviewed lockfile's sha256** at the top, with the date.

## Not verified

- **No line-by-line reading:** `unsafe` was counted in every crate and read only in thin-cell and synchrony.
- **Miri ran only the helper crates' published tests;** compio's own crates were not run under it (Miri has no io_uring), and synchrony's untested parts were read, not run.
- **The crates were not compared with their git tags;** crates.io's packages are what the build takes.
- **cargo-vet's audits** were taken as the organisations published them.
- **Licences** were read from manifest fields, not from the licence texts.
