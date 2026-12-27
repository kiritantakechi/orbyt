# honk: supply-chain review of forks and build dependencies

Reviewed for `honk` `v0.1.0-beta.8` (2026-12-24). `honk` pulls three crates from Git repositories owned by its principal author (`Glassyiris`): `boring-sys` (BoringSSL bindings) from `Glassyiris/boring-sys`, and `quiche` plus `octets` (QUIC transport) from `Glassyiris/quiche`. This review covers both Git forks, the crates pinned in `honk`'s Cargo lockfiles, `doona` (the embedded web UI) and its `pnpm` lockfiles, and `bpf-linker` (the host linker for `honk`'s eBPF programs).

Subject artifact: `honk` `v0.1.0-beta.8`, annotated tag `v0.1.0-beta.8` (signed with EdDSA key `0AC4943F4439EF16594AA895DBC2308D93B80034`; key identity unverified), commit `a0d602b353ab565babcc724d18dbaa9d49783c53`, archive `honk-0.1.0-beta.8.tar.gz`, sha256 `4733b6840d6d28dec85d8842e269af0a1652f8ce7bdd0c693434e28c25039647` (`PKG_HASH`). The OpenWrt package builds `crates/honk-core` with `--no-default-features` and `--features ebpf,native-ui,jemalloc,rprx`. Among the package patches in `feed/net/honk/patches`, patch `010` updates `serde_json` to resolve the advisories documented under [Crate dependencies](#crate-dependencies).

## Build inputs

| Input | Source | Pin |
|---|---|---|
| `honk` | `daeuniverse/honk` tag archive | commit `a0d602b353ab`, verified by `PKG_HASH` |
| `honk-core` crates | crates.io via `Cargo.lock` + patch `010` | 488 crates, each with a sha256 checksum |
| `boring-sys` 5.2.0 | `Glassyiris/boring-sys` Git repository | rev `3beb573b65ecaa69b7eefe3c2fecd074b97facd2` |
| `quiche` 0.30.2, `octets` 0.3.7 | `Glassyiris/quiche` Git repository | rev `05fae977205705b3cab8269ffb90aa726eaf3935` |
| `honk-ebpf` crates | crates.io via `crates/honk-ebpf/Cargo.lock` | 46 crates, each with a sha256 checksum |
| `doona` 0.1.0-rc.10 | `Zakkaus/doona` tag archive | commit `d620618db166`, verified by `PKG_HASH` |
| `pnpm` 11.15.1 | `registry.npmjs.org` tarball | verified by `HASH` (sha256) matching npm `dist.integrity` |
| `doona` npm packages | root and `apps/lite` `pnpm-lock.yaml` | 557 and 220 packages, each with a sha512 integrity digest |
| `bpf-linker` 0.11.0 | `aya-rs/bpf-linker` tag archive | commit `a85291e0d611`, verified by `PKG_HASH` |
| `bpf-linker` crates | `Cargo.lock` | 134 crates with sha256 checksums plus 1 Git dev-dependency |

## Pinned dependency graph

`honk` declares workspace versions in `[workspace.dependencies]` and overrides `boring-sys` graph-wide via `[patch.crates-io]` ([Cargo.toml](https://github.com/daeuniverse/honk/blob/a0d602b353ab565babcc724d18dbaa9d49783c53/Cargo.toml)):

| Location | Declaration |
|---|---|
| `[workspace.dependencies]` (L90–92) | `boring = "=5.2.0"` (feature `mlkem`), `boring-sys = "=5.2.0"`, `tokio-boring = "=5.2.0"` |
| `[workspace.dependencies]` (L116) | `quiche = { git = "https://github.com/Glassyiris/quiche", rev = "05fae977205705b3cab8269ffb90aa726eaf3935", default-features = false, features = ["boringssl-boring-crate"] }` |
| `[patch.crates-io]` (L207) | `boring-sys = { git = "https://github.com/Glassyiris/boring-sys", rev = "3beb573b65ecaa69b7eefe3c2fecd074b97facd2" }` |

Resolved `Cargo.lock` entries (L546–548, L2853–2855, L3102–3104):

```
boring-sys 5.2.0  git+https://github.com/Glassyiris/boring-sys?rev=3beb573b65ecaa69b7eefe3c2fecd074b97facd2#3beb573b65ecaa69b7eefe3c2fecd074b97facd2
octets 0.3.7      git+https://github.com/Glassyiris/quiche?rev=05fae977205705b3cab8269ffb90aa726eaf3935#05fae977205705b3cab8269ffb90aa726eaf3935
quiche 0.30.2     (same Git revision)
```

- **Checksummed crates.io dependencies.** `Cargo.lock` records 503 packages: 488 from crates.io (all carrying sha256 `checksum` fields), 3 from Git, and 12 workspace crates. `feed/devel/cargo.mk` builds with `cargo install --locked`, rejecting lockfile drift and verifying every downloaded crate checksum.
- **Full-SHA Git pins.** Cargo pins Git dependencies by 40-character commit SHA and caches checkouts under `$(DL_DIR)/cargo` (`feed/devel/cargo.mk`). Force-pushes cannot alter the resolved tree, though repository deletion could affect fresh uncached fetches.
- **Unmodified `octets`.** `octets` is pulled from the `quiche` fork solely because `quiche` references it as a workspace path dependency; its contents match upstream.
- **Graph-wide BoringSSL override.** `[patch.crates-io]` substitutes the forked `boring-sys` across all crates, and `quiche` links that same BoringSSL instance via `boringssl-boring-crate`.
- **Target link graph.** `cargo tree --locked -e normal,build` with the firmware feature set resolves 335 packages on `aarch64-unknown-linux-musl` (11 workspace crates, 321 crates.io crates, 3 Git crates); `x86_64-unknown-linux-musl` adds one proc-macro (`curve25519-dalek-derive`).
- **Trimmed feature set.** Upstream default features are `clash-api`, `jemalloc`, and `rprx`. The firmware build disables `clash-api` (omitting the Clash REST API, external UI downloader, and `zip` dependency), retains `jemalloc` and `rprx` (VLESS/VMess with REALITY, the sole consumer of the `boring-sys` hooks), and enables `ebpf` and `native-ui` (Axum native API plus embedded `doona`).
- **Isolated `honk-ebpf` workspace.** `crates/honk-ebpf/Cargo.lock` locks 48 packages (46 checksummed crates.io packages, 2 path crates, zero Git sources), compiled via `ci/ebpf-objects.sh` with `-Zbuild-std=core` against the toolchain's Rust 1.99.1 `rust-src`.

## `boring-sys` fork audit

| Property | Detail |
|---|---|
| Repository | `https://github.com/Glassyiris/boring-sys` (standalone repository created 2026-08-05; 7 commits total) |
| Pinned commit | `3beb573b65ecaa69b7eefe3c2fecd074b97facd2` (2026-09-02, `"fix(rprx): rebase clienthello fixup hunk onto boringssl 5.2.0"`), tip of `boring-sys-5.2` |
| Baseline commit | `90436a8e9a066b7f9a62aa9364449631a2e6f467` (`"boring-sys 5.2.0 baseline (crates.io)"`) |
| Vendored BoringSSL | `deps/boringssl` at BoringSSL commit `e2a57cfb4d915b4ba820585aef9fdee7bca13fe5` (2026-05-20) |

### Baseline verification

- **Exact crates.io baseline.** Commit `90436a8` is byte-for-byte identical to `boring-sys` `5.2.0` on crates.io (sha256 `6993efa9d9f0ebf3b0c02c8e868cfe37d0854cd021d51204480a91ce23d6e444`), differing only by Cargo's `.cargo-ok` extraction marker.
- **Matches `cloudflare/boring` `v5.2.0`.** `.cargo_vcs_info.json` maps to commit `6fdd0a54e81a1eecc76e587c685439d3f2ffdd09` (`v5.2.0`, 2026-06-19) in `cloudflare/boring`.
- **Matches upstream BoringSSL.** All 1,602 vendored files under `deps/boringssl` are byte-identical to `boringssl.googlesource.com` commit `e2a57cfb` (an ancestor of BoringSSL tag `0.20261105.0`).
- **Offline build script.** `build/main.rs` invokes `git submodule update` only if `deps/boringssl/CMakeLists.txt` is absent (it is present), copies the vendored tree to `OUT_DIR`, applies local patches via `git apply`, and runs CMake and `bindgen`. No prebuilt binaries exist in the repository.

### Fork diff

Three commits atop the baseline (`2` files changed, `+217/-0` lines):

| Commit | Author | Change |
|---|---|---|
| `91cf08e` | `agent <agent@local>`, committed by `eries` | Add `patches/rprx-client-hooks.patch` and apply it in `build/main.rs` |
| `b7fa8d9` | `eries <coloredflowers@outlook.com>` | Re-read `hs->session_id` from the serialized message after running the fixup callback |
| `3beb573` | `eries` | Adjust one hunk offset for BoringSSL as vendored in `5.2.0` |

- **`build/main.rs` (+3 lines)** applies `rprx-client-hooks.patch` unconditionally after upstream's `boring-pq.patch`.
- **`rprx-client-hooks.patch`** (~90 added C++ lines across 6 BoringSSL files) introduces two client-only TLS hooks required by REALITY:
  - `SSL_set1_client_x25519_private_key(ssl, key)`: derives the initial ClientHello X25519 share from a caller-supplied private key (`X25519_public_from_private`) instead of generating an internal keypair.
  - `SSL_set_client_hello_fixup_cb(ssl, cb)`: lets a callback rewrite the serialized ClientHello in place before transcript hashing and transmission, then refreshes `hs->session_id` so TLS 1.3 ServerHello `legacy_session_id` echo checks validate what was actually sent.
- **Provenance notes:** commits are unsigned; `eries <coloredflowers@outlook.com>` maps on GitHub to `Glassyiris`, principal author of `daeuniverse/honk`. Neither hook has been submitted upstream to `cloudflare/boring`.

### Security assessment

- **Narrow surface.** Cryptographic primitives, RNG, X.509 validation, Rust FFI bindings (`src/lib.rs`), and build tooling remain untouched outside the two client hooks.
- **Inert unless invoked.** Only `crates/honk-outbound/src/reality.rs` (under `rprx`) calls either hook:
  - generates a fresh 32-byte ephemeral key per connection via BoringSSL `RAND_bytes`, preserving ephemeral forward secrecy;
  - seals at most one ClientHello (aborting on HelloRetryRequest to prevent AES-GCM nonce reuse), validates message type and 32-byte session ID length, and fails closed (`return 0`) on any error;
  - replaces standard X.509 chain verification with REALITY's HMAC-SHA512 Ed25519 leaf key check (`verify_server_certificate`), as specified by the REALITY protocol.
- **Residual caveats:** rewriting post-binder invalidates TLS session resumption (unused by REALITY), and `RealityHandshake` drops its Rust-side ephemeral key buffer without explicit zeroization (BoringSSL zeroes its own copy via `OPENSSL_free`).
- **Pinned BoringSSL age.** Exact `=5.2.0` pinning leaves BoringSSL 677 commits behind BoringSSL `0.20261208.0` (`cloudflare/boring` `5.7.2`). Reviewing those 677 upstream commit subjects identified defensive overflow/allocation guards, a test-only ML-KEM constant-time tweak, and an AES-GCM-SIV assembly uninitialized read (unused by `honk`), with none flagged as remotely exploitable in TLS clients. `boring` `5.3.0`'s `&mut self` change on stateful `AeadCtx` (quiche#2383) does not affect `honk`, which uses stateless AES-GCM and ChaCha20-Poly1305 contexts only. No RustSec advisories match `boring`, `boring-sys`, or `tokio-boring` `5.2.0`.

## `quiche` fork audit

| Property | Detail |
|---|---|
| Repository | `https://github.com/Glassyiris/quiche` (fork of `cloudflare/quiche`) |
| Pinned commit | `05fae977205705b3cab8269ffb90aa726eaf3935` (2026-12-21, `"recovery: reserve control slots before the sent-packet limit"`) |
| Upstream merge base | `499e8a28828880b43b9c1b4d4a8f9a85c5a98e39` (2026-11-17) |
| Upstream parity | Incorporates all upstream commits through `cloudflare/quiche` `0.30.2` (`39247d722b59b470723cc4dad51ed2bad9f63d46`, 2026-12-18) |
| License | BSD-2-Clause (unchanged from upstream) |

### Fork diff and security assessment

- **Scope (`+4,616/-365` lines across 25 files vs `0.30.2`, `+1,564` non-test lines in `quiche/src`)**:
  - **TLS (`tls/`)**: shared `&Config` across connections, keying-material export, IP-literal certificate verification without SNI, and 1-RTT-only session resumption access.
  - **Congestion control**: Brutal rate-based sender (`recovery/gcongestion/brutal.rs`, capped at 1.25x configured rate for loss compensation), configurable BBR parameters, and pacer granularity tuning.
  - **Stream and packet bounds**: per-stream receive-chunk cap with compaction (`honk` sets `1,024` chunks alongside 32 MiB receive windows, bounding memory per peer), control-only send mode, reserved control slots below the outstanding-packet cap, and telemetry counters.
  - **Dependency bump**: `libc` `^0.2.191`.
- **Security findings**: QUIC packet protection, transport-parameter validation, Retry, and Stateless Reset logic match upstream `0.30.2`. Added `unsafe` blocks are confined to BoringSSL FFI calls in `tls/`, with zero `std::process`, `std::env`, filesystem/network I/O, or build-script changes. `honk` enforces `SslVerifyMode::PEER` by default on outbound QUIC (`crates/honk-outbound/src/quic/engine/tls.rs`). All 10 historical `cloudflare/quiche` advisories are resolved in or before `0.30.2` (note that automated scanners see only version `0.30.2` and will require manual comparison against future upstream advisories).

## Crate dependencies

- **RustSec advisory audit** (`rustsec/advisory-db` at `b935532`, 2026-12-23, evaluated after patch `010`):

  | Advisory | Crate | Classification | Impact in firmware |
  |---|---|---|---|
  | `RUSTSEC-2026-0620` | `curve25519-dalek` 4.1.3 | vulnerability (AVX-512 backend) | Linked via `boringtun`; affected backend is nightly `x86_64`-only (inactive on `aarch64` stable) |
  | `RUSTSEC-2026-0486` | `rustix` 1.1.5 | unsound (`xattr` helpers) | Linked via `honk-io`, which calls `io_uring` APIs only |
  | `RUSTSEC-2024-0449` | `unsafe-libyaml` 0.2.11 | unmaintained | Linked via `serde_yaml` for subscription parsing |
  | `RUSTSEC-2026-0543` | `chrono` 0.4.45 | unmaintained | Used for node timestamps and geodata scheduling |
  | `RUSTSEC-2026-0574`..`-0582` | `heapless` 0.9.3 | unsound | Dev/test only (`smoltcp`), excluded from firmware binary |
  | `RUSTSEC-2025-0134` | `rustls-pemfile` 2.2.0 | unmaintained | Test-only, excluded from firmware binary |

  Upstream `Cargo.lock` shipped `serde_json` `1.0.154` (`RUSTSEC-2026-0649`, `-0650`, `-0659`), where a crafted `vmess://` subscription link could trigger `-0650` and terminate `honk`; package patch `010` upgrades `serde_json` to close it ([write-up](../patches.md)). `honk-ebpf` triggers zero advisories.
- **Build scripts and native code**: 37 crates in the firmware graph run `build.rs` scripts, performing local C/CMake/make compilation only (zero network downloads). Prebuilt objects exist only for Windows targets (`ring` and `aws-lc-sys` NASM objects), never linked on Linux. Native C/C++ compiled from source comprises BoringSSL, AWS-LC (`0.46.0` for `rustls` HTTPS downloads), `ring` (`0.17.14` for `boringtun`), bundled SQLite, and `jemalloc`. All 324 external crate licenses are permissive and compatible with `honk`'s `GPL-3.0-only`.

## `doona` web UI

| Property | Detail |
|---|---|
| Source | `Zakkaus/doona`, tag `v0.1.0-rc.10`, commit `d620618db166a72e99c071fe06d8bedcf2bca705` (`AGPL-3.0-only`) |
| Archive | `doona-0.1.0-rc.10.tar.gz`, sha256 `7ddeb82724ca2f2b4418d46b6dc7f1e1478b9efbece4fc20b709132967f717c2` (`PKG_HASH`) |
| Upstream `honk` pin | `.github/ci/pins.env`: `DOONA_VERSION=0.1.0-rc.10`, `DOONA_REVISION=d620618db166a72e99c071fe06d8bedcf2bca705` |
| `pnpm` | `11.15.1` (`packageManager`), sha256 `27460629b10111604e7f98882753b53398986820c20e0a065f3a4a5e9e7db71f` (`HASH`) |

- **Licensing**: `honk-core` (`GPL-3.0-only`) embeds and serves unmodified `doona` (`AGPL-3.0-only`), permitted under Section 13 of both licenses with bundled third-party notices preserved (`tools/notices.mjs`).
- **Lockfile and lifecycle hygiene**: both independent lockfiles (`pnpm-lock.yaml` with 557 packages and `apps/lite/pnpm-lock.yaml` with 220 packages) are installed with `--frozen-lockfile` (`feed/devel/pnpm.mk`), resolving exclusively from `registry.npmjs.org` via sha512 `integrity` digests. `pnpm` 11 enforces `strict-dep-builds` (only `esbuild`'s `install.js` runs, using the locked platform package) and `minimum-release-age` (1,440 minutes, queried against npm registry metadata).
- **Runtime behavior and advisories**: built assets issue same-origin API requests only (plus static external links to documentation), strip bundled web fonts, and have zero production `pnpm audit --prod` advisories (4 moderate dev-only advisories in `minimatch`/`semver` via ESLint and Babel do not ship).

## `bpf-linker`

| Property | Detail |
|---|---|
| Source | `aya-rs/bpf-linker`, tag `v0.11.0`, commit `a85291e0d6112ec86e0331b68779ba07f7a5a1e9` (`MIT OR Apache-2.0`) |
| Archive | `bpf-linker-0.11.0.tar.gz`, sha256 `e32948056bd2604cdcc7fb384155feaf52f05512e02f4e8a7368af48e22f30f2` (`PKG_HASH`) |
| Upstream `honk` pin | `.github/ci/pins.env`: `BPF_LINKER_VERSION=0.11.0` |

- Built from source on the host with `cargo install --locked --features llvm-23` against `rustc`'s shared LLVM library (`LLVM_PREFIX`), bypassing `llvm-sys` discovery (`no-llvm-linking`) and performing zero network fetches in `build.rs`. Only dev-dependency `rustix` `1.1.3` matches an advisory and is not compiled.

## Runtime downloads on the router

When `honk` runs with its native API enabled, it refreshes geodata daily from `raw.githubusercontent.com/MetaCubeX/meta-rules-dat` (with `fastly.jsdelivr.net` fallback) over `rustls` + AWS-LC, verifying the companion `.sha256sum` file (transport integrity only) and storing files on `/mnt/data/honk` when the data disk is mounted or `tmpfs` otherwise. Note that in Orbyt's architecture, subscription fetching is handled by `orbyt-proxy` rather than `honk-core`.

## Acceptance conditions

**Accepted subject to ongoing controls:**

1. Keep `PKG_HASH`, `--locked` (`feed/devel/cargo.mk`), and `--frozen-lockfile` (`feed/devel/pnpm.mk`), modifying lockfiles only via reviewed series patches.
2. Preserve `$(DL_DIR)/cargo` or mirror `Glassyiris/boring-sys` and `Glassyiris/quiche` so pinned Git revisions remain fetchable.
3. Track `cloudflare/quiche`, `cloudflare/boring`, and BoringSSL releases manually against the pinned forks on every upstream advisory or release.
4. Configure only trusted QUIC proxy nodes and DoQ/DoH3 resolvers (bounded at 32 MiB receive window per stream).
5. Keep `PNPM_VERSION` aligned with `doona`'s `packageManager` field.
6. Retain `MetaCubeX/meta-rules-dat` as an explicit trust assumption whenever geodata rules and the native API are enabled.
7. Drop `feed/net/honk/patches/010-*` once upstream `honk` locks `serde_json >= 1.0.157`.
8. Re-run the upgrade verification checklist below on every `honk`, `doona`, `pnpm`, or `bpf-linker` version bump.

## Upgrade re-verification checklist

1. **`honk` `Cargo.toml`**: verify Git dependency URLs, owners, and full commit hashes, and check exact `boring*` pins.
2. **`honk` `Cargo.lock`**: confirm every crates.io entry has a sha256 `checksum` and every Git entry uses a 40-char SHA; inspect `cargo tree --locked -e normal,build` for `aarch64` and `x86_64` musl targets.
3. **`boring-sys` baseline**: diff the fork's baseline commit against the official crates.io tarball, `cloudflare/boring` tag, and upstream BoringSSL submodule commit.
4. **`boring-sys` delta**: read the full diff from baseline to pinned revision; confirm changes remain confined to `patches/` and `build/main.rs` with zero downloads or binaries.
5. **REALITY caller**: confirm per-connection `RAND_bytes` ephemeral key generation, single-ClientHello sealing, fail-closed return values, and HMAC leaf verification.
6. **`quiche` merge base and delta**: diff against the corresponding `cloudflare/quiche` release; verify packet protection, transport parameters, Retry/tokens, and build scripts remain upstream's, and audit every new `unsafe` block or I/O call.
7. **`quiche` advisories**: cross-check all `cloudflare/quiche` GitHub advisories and RustSec entries against the fork's commit history.
8. **Crate advisories and build scripts**: audit `honk`, `honk-ebpf`, and `bpf-linker` lockfiles against RustSec, and inspect `build.rs` and licenses for newly added crates in the firmware graph.
9. **`doona` and `pnpm`**: verify `DOONA_REVISION` parity, `AGPL-3.0-only` license compatibility, sha512-only npm registry lockfiles, `allowBuilds` whitelist, `pnpm audit --prod`, and `PNPM_VERSION` / `dist.integrity` parity.
10. **`bpf-linker`**: verify `BPF_LINKER_VERSION` parity, crates.io `.cargo_vcs_info.json` commit match, `llvm-sys` major version alignment with `rustc`, and offline `build.rs` behavior.
11. **Runtime endpoints**: re-check geodata URLs, default connectivity-check URL, and absence of `clash-api`.

## Scope limitations

- Static source review only: REALITY hooks and forked QUIC flow-control paths were not fuzz-tested against hostile peers.
- Upstream BoringSSL commits subsequent to the May 2026 pin were triaged by commit subject rather than line-by-line diff review.
- Git commit authorship identities on unsigned commits were recorded from GitHub metadata without cryptographic verification.
- Crate and npm licenses were catalogued from manifest metadata (aside from direct inspection of BoringSSL, `aws-lc-sys`, `jemalloc`, and SQLite license files).
- Prebuilt host Node/bundler binaries (`esbuild`, `rollup`, `rolldown`, `lightningcss`) were verified by lockfile sha512 digest without binary disassembly.
