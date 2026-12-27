# `orbyt-daemons`: supply-chain review of Rust crates and `xterm.js`

Reviewed: 2026-12-25. Covers every crate pinned in `crates/Cargo.lock` for `orbyt-terminal`, `orbyt-discovery`, and `orbyt-proxy`, together with `xterm.js` installed by `orbyt-terminal` for LuCI's web terminal page. All workspace crates forbid `unsafe` code.

Reviewed lockfile: `crates/Cargo.lock`, sha256 `dfab4df904315402779d36788cb9e7149bdc2816ee43250a88cca73c7e01ccc8`. `just unit-test` fails whenever the lockfile hash changes until the checks [below](#re-check-on-upgrade) are repeated and this digest is updated.

## Build inputs

| Input | Source | Pin |
|---|---|---|
| Workspace crates | crates.io, `crates/Cargo.lock` | 118 crates, each with a SHA-256 checksum |
| `@xterm/xterm` 6.0.0, `@xterm/addon-fit` 0.11.0 | `registry.npmjs.org` tarballs | `HASH` in `feed/utils/orbyt-daemons/Makefile` |

- **Every crates.io package carries a SHA-256 checksum.** `Cargo.lock` (version 4) lists 122 packages: 118 from crates.io (each pinned by `checksum`) and the 4 workspace crates, with no git sources. OpenWrt builds each binary with `cargo install --locked` (`feed/devel/cargo.mk`), rejecting lockfile drift and verifying every downloaded archive against its recorded checksum.
- **Target dependency set.** `cargo tree --locked -e normal,build` resolves the same 89 crates for both `aarch64-unknown-linux-musl` and `x86_64-unknown-linux-musl`. Of those, 76 are linked into the target binaries and 13 run only on the build host as procedural macros or build-script helpers: `syn`, `quote`, `proc-macro2`, `unicode-ident`, `thiserror-impl`, `serde_derive`, `futures-macro`, `pastey`, `cfg_aliases`, `version_check`, `cc`, `find-msvc-tools`, and `shlex`. The remaining 29 lockfile entries target non-Linux platforms (Windows, WASI, Hermit, or `libc`-backed `errno`) or `compio` dev-dependencies (`loom`), and are never compiled for the router.
- **26 of the 89 crates are used exclusively by `orbyt-proxy`** for TOML/JSON parsing (`toml`, `serde`, `serde_json`), node-name regular expressions (`regex`), and direct HTTPS subscription downloads (`rustls` over `ring`). `orbyt-proxy` loads root certificates from the router's `ca-bundle` package rather than bundling root CAs in a crate.
- **`compio`'s `macros` feature is disabled.** Daemons initialize the runtime explicitly via `Runtime::new()` and `block_on` rather than `#[compio::main]`, avoiding an additional procedural-macro dependency subtree on the build host.

## Versions

As of 2026-12-25 against the crates.io index, no pinned crate is yanked. Crates not on their newest major/minor release fall into two categories. First, transitive pins held by upstream dependents or workspace constraints:

| Crate | Pinned | Newest | Held by |
|---|---|---|---|
| `getrandom` | 0.2.17 | 0.4.4 | `ring` 0.17.14 |
| `lock_api` | 0.4.14 | 0.5.0 | `spin` 0.9.9 |
| `nix` | 0.31.4 | 0.32.0 | `compio-signal` 0.10.1 (Unix only) |
| `quick-xml` | 0.42.0 | 0.43.0 | workspace manifest |
| `smallvec` | 1.16.6 | 2.0.0 | `compio-driver` 0.12.5 |
| `spin` | 0.9.9 | 0.12.3 | `flume` 0.12.0 |

Second, SemVer-compatible patch updates available for the next routine lockfile refresh: `cc` 1.16.0, `compio-buf` 0.8.4, `compio-driver` 0.12.8, `compio-executor` 0.1.5, `compio-io` 0.10.3, `compio-net` 0.12.6, `compio-runtime` 0.12.7, `libc` 0.2.192, `pastey` 0.2.4, `rustix` 1.1.7, `smallvec` 1.16.7, `thiserror` and `thiserror-impl` 2.0.24, and `tracing` 0.1.45.

None of the pinned versions carries an open security advisory. `@xterm/xterm` 6.0.0 and `@xterm/addon-fit` 0.11.0 match the npm `latest` tags.

## Publishers and audit coverage

Crate ownership comes from crates.io, and audit status comes from `cargo-vet` 0.10.4 importing the nine public registries (Mozilla, Google, Bytecode Alliance, ISRG, Zcash, Embark Studios, Ariel OS, Actix, Fermyon) fetched on 2026-12-25. A trusted publisher is one trusted by at least one imported audit organization.

| Standing | Crates |
|---|---|
| Audited `safe-to-deploy` at pinned version | `cfg_aliases`, `futures-channel`, `futures-core`, `futures-io`, `futures-macro`, `futures-sink`, `pastey`, `quote`, `shlex`, `subtle`, `untrusted` |
| Rust project | `cc`, `cfg-if`, `find-msvc-tools`, `libc`, `log`, `regex`, `regex-automata`, `regex-syntax`, `socket2`; `futures-task`, `futures-util` (earlier versions audited) |
| Trusted publishers | `dtolnay`: `itoa`, `proc-macro2`, `serde`, `serde_core`, `serde_derive`, `serde_json`, `syn`, `thiserror`, `thiserror-impl`, `unicode-ident`, `zmij`; `BurntSushi`: `aho-corasick`, `memchr`; `epage` (`toml-rs`): `serde_spanned`, `toml`, `toml_datetime`, `toml_parser`, `winnow`; `ctz` (`rustls`): `rustls`, `rustls-pki-types`; `Amanieu`: `lock_api`, `scopeguard`; `sunfishcode` (Bytecode Alliance): `linux-raw-sys`, `rustix`; `seanmonstar`: `httparse`; `alexcrichton`: `scoped-tls`; `Darksonn` (`tokio`): `bytes`, `slab`; `cuviper`: `either` |
| Established projects, earlier versions audited | `arrayvec`, `bitflags`, `crossbeam-queue`, `getrandom` (`rust-random`), `once_cell`, `pin-project-lite`, `ring`, `rustls-webpki` (`rustls`), `smallvec`, `spin`, `tracing`, `tracing-core`, `version_check`, `zeroize` (`RustCrypto`) |
| Established projects, unaudited | `crossbeam-utils` (`crossbeam-rs`), `event-listener` and `polling` (`smol-rs`), `io-uring` (`tokio-rs`), `nix` (`nix-rust`), `quick-xml` (three maintainers) |
| Single maintainer, widely deployed | `lexopt` (`ripgrep`'s CLI parser), `flume` (`zesterer`), `slotmap` (`orlp`) |
| `compio` ecosystem | `compio`, `compio-buf`, `compio-driver`, `compio-executor`, `compio-io`, `compio-log`, `compio-net`, `compio-process`, `compio-runtime`, `compio-signal`, `compio-send-wrapper` (Berrysoft); `synchrony`, `thin-cell` (`compio-rs`, George-Miao); `local-event`, `mod_use` (George-Miao) |

- **`ring`** wraps BoringSSL primitives behind a Rust API maintained by Brian Smith. Mozilla trusts 0.17.11 (published by `ctz` of `rustls`) and audited the diff to 0.17.14. `rustls` marks `ring::default_provider` deprecated because `ring` lacks post-quantum key exchange, whereas `aws-lc-rs` requires CMake and a C++ toolchain across every cross-compilation target.
- **`compio`** (15 crates, ~40,000 lines including Windows backends) has no third-party `cargo-vet` audit set; Apache Iggy builds on `compio` 0.19, and 178 crates on crates.io depend on it.

## Known advisories

- **RustSec:** `cargo-audit` 0.22.2 against `rustsec/advisory-db` (`bc59f0e1`, 2026-12-24) reports zero advisories (including unmaintained, unsound, and yanked entries). `cargo-deny` 0.21.0 passes `advisories`, `licenses`, `bans`, and `sources` under the configuration in [Re-check on upgrade](#re-check-on-upgrade).
- **Previously disclosed advisories fixed in our pinned versions** along untrusted input paths: `quick-xml` `RUSTSEC-2026-0194` and `RUSTSEC-2026-0195` (quadratic duplicate-attribute scan and unbounded `NsReader` namespace declarations, fixed in 0.41.0; `orbyt-discovery` bounds UDP datagrams to 9,000 bytes and HTTP metadata requests to 64 KiB); `rustls` `RUSTSEC-2026-0285` and `RUSTSEC-2026-0346`..`0349` (fixed in 0.23.46) and `rustls-webpki` `RUSTSEC-2026-0098`, `0099`, and `0382` (fixed in 0.103.16); `serde_json` `RUSTSEC-2026-0650` (deep-nesting stack overflow, fixed in 1.0.157); and `ring` `RUSTSEC-2025-0009` (fixed in 0.17.12).
- **npm:** the npm advisory database reports zero advisories for `@xterm/xterm` 6.0.0 and `@xterm/addon-fit` 0.11.0.
- **OSV:** not queried separately (`api.osv.dev` was outside the offline review environment).

## Unsafe code

All `unsafe` blocks executed at runtime reside in third-party dependencies, primarily OS syscall/FFI bindings (`linux-raw-sys`, `rustix`, `libc`, `nix`, `io-uring`, `socket2`), `compio-driver`, and `ring`'s C/assembly routines. `rustls`, `toml`, and `toml_parser` (with our enabled features) forbid `unsafe`. `compio`'s internal helper crates were exercised under Miri (`nightly-2026-12-13` / `2026-12-15`):

| Crate | Miri verification |
|---|---|
| `thin-cell` 0.2.2 | 37 unit tests, 13 doc-tests, 22 `tests/unsync.rs` tests, and 121 `tests/sync.rs` tests pass, including `test_cast_back` |
| `compio-send-wrapper` 0.7.2 | 16 tests pass (leaks reported only in an intentional panic test) |
| `synchrony` 0.1.9 | 4 `atomic` tests pass; `bilock`, `waker_slot`, `async_flag`, and `event` were inspected manually |
| `local-event` 0.1.3, `mod_use` 0.2.3 | zero `unsafe` blocks |

**`thin-cell` provenance fix.** `thin-cell` 0.2.1 stored a `ThinCell<dyn Trait>` vtable pointer as `usize` and reconstructed the fat pointer without provenance (UB flagged by Miri on first borrow), and its multi-threaded guard dropped its lock while still holding `&mut T`. Both fixes were upstreamed (`compio-rs/thin-cell` PRs #13 and #14) and released in `thin-cell` 0.2.2 (`33e1656`, crates.io sha256 `f2036388a5cdd9853ca295ef7a85c77ddfcba3057e604c779519c1fe91090e7f`) with Miri enabled in upstream CI.

## Build scripts and prebuilt artifacts

17 crates in the target graph carry a `build.rs`: `compio-driver`, `crossbeam-utils`, `httparse`, `io-uring`, `libc`, `nix`, `proc-macro2`, `quote`, `ring`, `rustix`, `rustls`, `serde`, `serde_core`, `serde_json`, `slotmap`, `thiserror`, and `zmij`. Sixteen only probe `rustc` version or emit `cfg` flags; `ring` compiles its bundled C and pregenerated assembly (`pregenerated/`) with the target C compiler (its 17 Windows object files are unused on Linux). None performs network access. `xterm.js` and `addon-fit` have zero runtime dependencies and install directly from their published npm tarballs.

## Licenses

Verified via `cargo-deny` against crate `license` metadata: `MIT`, `Apache-2.0`, or `MIT OR Apache-2.0` (78 crates), `Unlicense OR MIT` (`aho-corasick`, `memchr`), `Apache-2.0 OR ISC OR MIT` (`rustls`), `ISC` (`rustls-webpki`, `untrusted`), `BSD-3-Clause` (`subtle`), `Zlib` (`slotmap`), `Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT` (`rustix`, `linux-raw-sys`), `(MIT OR Apache-2.0) AND Unicode-3.0` (`unicode-ident`, host-only), and `Apache-2.0 AND ISC` (`ring`). `xterm.js` and `addon-fit` are `MIT` (`xterm.js`'s `LICENSE` file is installed alongside its bundle).

All dependency licenses are compatible with the workspace's `GPL-3.0-only` license (`crates/Cargo.toml`; `ring`'s BoringSSL-derived `Apache-2.0` code is compatible with GPLv3 rather than GPLv2). `feed/utils/orbyt-daemons/Makefile` declares `GPL-3.0-only GPL-2.0-only MIT` covering the Rust binaries, device shell scripts, and `xterm.js`.

## Conclusion

**Accepted, subject to two ongoing conditions:**
1. **Locked builds only:** always build with `--locked` (`feed/devel/cargo.mk`), updating `crates/Cargo.lock` only alongside a full re-review.
2. **Re-review on every lockfile change** using the procedure below.

## Re-check on upgrade

1. **Sources:** verify every crates.io entry carries a `checksum` and no git or non-crates.io registry sources appear (`cargo deny check sources`).
2. **Dependency delta:** inspect `cargo tree --locked -e normal,build` for both musl targets and review publisher/audit standing for any newly introduced crate (`cargo vet`, `cargo vet suggest`).
3. **Advisories and licenses:** from `crates/`, run `cargo audit` and `cargo deny check advisories licenses bans sources` with this `deny.toml`:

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

4. **Build scripts:** audit new or modified `build.rs` scripts to confirm zero network calls, zero arbitrary process execution beyond target compilers, and zero linked prebuilt binaries.
5. **`compio` helper crates:** run `cargo +nightly miri test` on any updated `compio`, `synchrony`, or `thin-cell` release (confirming `thin-cell`'s `test_cast_back` passes).
6. **`xterm.js`:** verify the npm tarball SHA-256 and check npm's advisory database when bumping `XTERM_VERSION` or `XTERM_FIT_VERSION`.
7. **Update the reviewed lockfile SHA-256** and review date at the top of this document.

## Scope limits

- **`unsafe` audit depth:** `unsafe` blocks were inventoried across all crates and read line-by-line in `thin-cell` and `synchrony`, not across all standard ecosystem crates.
- **Miri coverage:** Miri executed published tests of `compio`'s helper crates (`io_uring` syscalls themselves are not supported under Miri).
- **Crate tarballs vs. upstream git tags:** crates.io tarballs (what Cargo compiles) were audited directly rather than diffed against upstream git tags.
- **External `cargo-vet` imports and manifest license strings** were accepted as published.
