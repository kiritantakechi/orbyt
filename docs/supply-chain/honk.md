# honk: review of the forks and the build's dependencies

Reviewed: 2026-12-24, for v0.1.0-beta.8. honk takes three crates from the git repositories of one owner, `Glassyiris`, who is honk's principal author: boring-sys (its BoringSSL bindings) from `Glassyiris/boring-sys`, and quiche with its octets (its QUIC stack) from `Glassyiris/quiche`. The review also covers the crates honk's lockfiles pin, doona (the web UI honk embeds) with its npm dependencies, and bpf-linker, the host tool that links honk's eBPF objects.

Subject: honk v0.1.0-beta.8, tag `v0.1.0-beta.8` (annotated, signed with the EdDSA key `0AC4943F4439EF16594AA895DBC2308D93B80034`; the key itself was not checked), commit `a0d602b353ab565babcc724d18dbaa9d49783c53`, `honk-0.1.0-beta.8.tar.gz`, sha256 `4733b6840d6d28dec85d8842e269af0a1652f8ce7bdd0c693434e28c25039647` (`PKG_HASH`). The recipe builds `crates/honk-core` with `--no-default-features` and the features `ebpf,native-ui,jemalloc,rprx`; of its patches (`feed/net/honk/patches`) one touches a dependency: 010 moves serde_json to a version without the advisories [below](#the-crates).

## What the build takes

| Input | Source | Pin |
|---|---|---|
| honk | `daeuniverse/honk`, tag archive | commit `a0d602b353ab`, `PKG_HASH` |
| honk-core's crates | crates.io, honk's `Cargo.lock` with patch 010 | 488 crates, a sha256 each |
| boring-sys 5.2.0 | `Glassyiris/boring-sys`, git | rev `3beb573b65ecaa69b7eefe3c2fecd074b97facd2` |
| quiche 0.30.2, octets 0.3.7 | `Glassyiris/quiche`, git | rev `05fae977205705b3cab8269ffb90aa726eaf3935` |
| honk-ebpf's crates | crates.io, `crates/honk-ebpf/Cargo.lock` | 46 crates, a sha256 each |
| doona 0.1.0-rc.10 | `Zakkaus/doona`, tag archive | commit `d620618db166`, `PKG_HASH` below |
| pnpm 11.15.1 | registry.npmjs.org | `HASH` below |
| doona's npm packages | two pnpm lockfiles | 557 and 220 packages, a sha512 each |
| bpf-linker 0.11.0 | `aya-rs/bpf-linker`, tag archive (not the crates.io package) | commit `a85291e0d611`, `PKG_HASH` below |
| bpf-linker's crates | its `Cargo.lock` | 134 crates, a sha256 each; one git dev-dependency |

## Pinned versions

honk names its versions in `[workspace.dependencies]` and swaps in the boring-sys fork with `[patch.crates-io]` ([Cargo.toml](https://github.com/daeuniverse/honk/blob/a0d602b353ab565babcc724d18dbaa9d49783c53/Cargo.toml)):

| Item | Value |
|---|---|
| `[workspace.dependencies]` (L90–92) | `boring = "=5.2.0"` (feature `mlkem`), `boring-sys = "=5.2.0"`, `tokio-boring = "=5.2.0"` |
| `[workspace.dependencies]` (L116) | `quiche = { git = "https://github.com/Glassyiris/quiche", rev = "05fae977205705b3cab8269ffb90aa726eaf3935", default-features = false, features = ["boringssl-boring-crate"] }` |
| `[patch.crates-io]` (L207) | `boring-sys = { git = "https://github.com/Glassyiris/boring-sys", rev = "3beb573b65ecaa69b7eefe3c2fecd074b97facd2" }` |

Cargo.lock (L546–548, L2853–2855, L3102–3104):

```
boring-sys 5.2.0  git+https://github.com/Glassyiris/boring-sys?rev=3beb573b65ecaa69b7eefe3c2fecd074b97facd2#3beb573b65ecaa69b7eefe3c2fecd074b97facd2
octets 0.3.7      git+https://github.com/Glassyiris/quiche?rev=05fae977205705b3cab8269ffb90aa726eaf3935#05fae977205705b3cab8269ffb90aa726eaf3935
quiche 0.30.2     (the same source)
```

- **Every crates.io package carries a checksum.** Cargo.lock lists 503 packages: 488 from crates.io, each with a sha256 `checksum`, 3 from git, and the 12 crates of honk's own. The recipe builds honk-core with `cargo install --locked` (`feed/devel/cargo.mk`), so Cargo refuses a lockfile change and checks every crate it downloads against its checksum.
- **The git packages are pinned by full commit only.** Cargo records no checksum for a git package: the commit id is the pin. A force-push cannot change what is built; a deleted branch or repository can make the commit unfetchable. Cargo keeps its git checkouts in `CARGO_HOME`, which the feed sets to `$(DL_DIR)/cargo` (`feed/devel/cargo.mk`).
- **octets comes from the fork with quiche,** which depends on it by path inside the fork's workspace. Its code is upstream's.
- **`[patch]` replaces boring-sys in the whole graph,** whatever the features: the patched BoringSSL is linked even without `rprx`, and quiche uses it too (`boringssl-boring-crate`) instead of building one of its own.
- **What the firmware links.** `cargo tree --locked -e normal,build` with the recipe's features gives 335 packages for `aarch64-unknown-linux-musl`: 11 of honk's own, 321 from crates.io and the 3 git packages; `x86_64-unknown-linux-musl` adds one, curve25519-dalek's derive macro.
- **Default features dropped.** honk-core's defaults are `clash-api`, `jemalloc` and `rprx`. The recipe drops `clash-api` (D8): no Clash REST API and no external-UI download (`zip` is not in the firmware set). It keeps `jemalloc` and `rprx` (the VLESS and VMess handlers with REALITY, the only user of the boring-sys hooks), and adds `ebpf` and `native-ui` (the native API, with axum, and the embedded doona).
- **honk-ebpf** is outside the workspace and has its own Cargo.lock: 48 packages, 46 from crates.io with checksums, 2 path crates, no git. honk's `ci/ebpf-objects.sh` builds it with `-Zbuild-std=core`, which also compiles `core` from the `rust-src` of the build's Rust 1.99.1.

## The boring-sys fork

| Item | Value |
|---|---|
| Repository | https://github.com/Glassyiris/boring-sys, created 2026-08-05; not a GitHub fork ("another for boring-sys"); 7 commits in all |
| Resolved commit | `3beb573b65ecaa69b7eefe3c2fecd074b97facd2` (2026-09-02, "fix(rprx): rebase clienthello fixup hunk onto boringssl 5.2.0"), tip of branch `boring-sys-5.2`; the default branch `master` holds the same work on 5.1.0 |
| Base | `90436a8e9a066b7f9a62aa9364449631a2e6f467`, "boring-sys 5.2.0 baseline (crates.io)" |
| BoringSSL | vendored in `deps/boringssl`, BoringSSL commit `e2a57cfb4d915b4ba820585aef9fdee7bca13fe5` (2026-05-20) |

### Fork point

- **The base is the crates.io package, not a git history.** `90436a8` is byte-identical to the crates.io package boring-sys 5.2.0 (sha256 `6993efa9d9f0ebf3b0c02c8e868cfe37d0854cd021d51204480a91ce23d6e444`, as the crates.io index lists it), apart from Cargo's extraction marker `.cargo-ok`. Its parent `7f7f40e` is likewise the package 5.1.0.
- **That package is cloudflare/boring's v5.2.0.** Its `.cargo_vcs_info.json` names `6fdd0a54e81a1eecc76e587c685439d3f2ffdd09` in https://github.com/cloudflare/boring, the commit of tag `v5.2.0` (2026-06-19).
- **The BoringSSL source matches upstream.** All 1,602 files of `deps/boringssl` (the crate keeps only the file kinds its `include` list names) are byte-identical to BoringSSL commit `e2a57cfb`, the submodule commit cloudflare/boring's v5.2.0 records, fetched from boringssl.googlesource.com. That commit is untagged; it is an ancestor of BoringSSL's tag `0.20261105.0`, so it lies on BoringSSL's main line.
- **The build script fetches nothing.** It runs `git submodule update` only when `deps/boringssl/CMakeLists.txt` is missing, which it is not. It copies the tree to `OUT_DIR`, runs `git init` and `git apply` for its patches, then CMake and bindgen. The package and the fork contain no prebuilt objects.

### Changes

Three commits on the base, 2 files, +217/−0:

| Commit | Author | Content |
|---|---|---|
| `91cf08e` | `agent <agent@local>`, committed by `eries` | adds `patches/rprx-client-hooks.patch` and applies it in `build/main.rs` |
| `b7fa8d9` | `eries <coloredflowers@outlook.com>` | after the fixup callback, re-reads `hs->session_id` from the message |
| `3beb573` | `eries` | moves one hunk header to BoringSSL as 5.2.0 vendors it |

- **`build/main.rs` (+3 lines)** applies the patch after upstream's `boring-pq.patch`, unconditionally: no Cargo feature gates it, so every build from this fork carries the hooks.
- **The patch** (6 BoringSSL files, about 90 added lines) adds two client-side functions:
  - `SSL_set1_client_x25519_private_key(ssl, key)`: the X25519 key share of the first ClientHello uses a caller-supplied private key (`X25519_public_from_private`) instead of a fresh random one (`X25519_keypair`).
  - `SSL_set_client_hello_fixup_cb(ssl, cb)`: a callback that may rewrite the serialized ClientHello in place, after it is complete (binder included) and before it enters the transcript and the wire. Afterwards `hs->session_id` is re-read from the message, so the TLS 1.3 session-id echo check compares the ServerHello against what was sent.
  REALITY needs both: its client hides an authenticated token in `legacy_session_id`, keyed by ECDH between its ephemeral key and the server's REALITY key.
- **The patch applies cleanly** to the vendored BoringSSL after `boring-pq.patch`, with `git apply` as the build script runs it (one hunk at an offset).
- **Authorship and review:** no commit is signed (GitHub: "unsigned"). Three of the seven commits (the 5.1.0 baseline and both versions of the hooks commit) are authored `agent <agent@local>`, an AI tool's identity. GitHub maps `eries <coloredflowers@outlook.com>` to the account `Glassyiris`, which has 896 of the contributions to daeuniverse/honk; honk's `Cargo.toml` names `Glassyiris/honk` as its repository. Nothing of the fork was proposed to cloudflare/boring (no issues or pull requests by that account).

### Security-relevant findings

- **Nothing outside the two client hooks.** No change to crypto primitives, randomness, certificate or X.509 handling, the Rust bindings (`src/lib.rs`), or the build script beyond the one apply line; no endpoints, no binaries, no execution beyond upstream's `git`, CMake and bindgen.
- **The hooks are inert unless called.** The only caller is honk-outbound's REALITY client (`crates/honk-outbound/src/reality.rs`, feature `rprx`, which the firmware enables):
  - the preset key is 32 bytes from BoringSSL's `RAND_bytes`, new for every connection, so forward secrecy is that of a random ephemeral key;
  - the callback seals one ClientHello only (a HelloRetryRequest would reuse the AES-GCM key and nonce), checks the message type and a 32-byte session id, and returns 0 on any failure, which aborts the handshake: no unauthenticated REALITY ClientHello is sent;
  - REALITY turns ordinary certificate verification off (`skip_verify`) and checks instead that the server's Ed25519 leaf signature equals HMAC-SHA512(authKey, its public key) (`verify_server_certificate`). That is REALITY's design, not the fork's.
- **Caveats, read from source:** the callback runs after the PSK binder, so a rewrite invalidates resumption (the patch says so; REALITY does not resume). BoringSSL zeroes the preset key when it frees it (`OPENSSL_free`); honk's own copy of the key and of the auth key (`RealityHandshake`) is freed without zeroing.
- **Stale.** honk pins boring, boring-sys and tokio-boring `=5.2.0`, because the fork patches exactly that version. cloudflare/boring is at 5.7.2 (2026-12-15); BoringSSL's tag `0.20261208.0` is 677 commits past the pinned BoringSSL. BoringSSL publishes no advisories. A scan of those 677 commit subjects for fixes found hardening whose messages call it unreachable (an `SSLBuffer::EnsureCap` overflow guard, a loop index in `pki/`), faults that need a failed allocation (a leak in `X509_check_host`, a double free in `rand`), a constant-time fix in ML-KEM's test-only key format, and a read of uninitialized data in the AES-GCM-SIV assembly, a cipher honk does not use; none is described as exploitable in a TLS client. This is a subject scan, not a review.
- **One fix in the boring crate after 5.2.0 does not apply:** 5.3.0 made `AeadCtx` sealing take `&mut self`, for the stateful TLS AEADs (quiche#2383). Those constructors do not exist in 5.2.0, and honk uses only the stateless AES-GCM and ChaCha20-Poly1305 contexts.
- **Advisories:** RustSec has none for boring, boring-sys or tokio-boring. cloudflare/boring's one GitHub advisory (CVE-2023-6180) concerns tokio-boring 4.0.0.

## The quiche fork

| Item | Value |
|---|---|
| Repository | https://github.com/Glassyiris/quiche, a fork of cloudflare/quiche |
| Resolved commit | `05fae977205705b3cab8269ffb90aa726eaf3935` (2026-12-21, "recovery: reserve control slots before the sent-packet limit") |
| Merge base with upstream | `499e8a28828880b43b9c1b4d4a8f9a85c5a98e39` (2026-11-17) |
| Holds upstream's | release 0.30.2, `39247d722b59b470723cc4dad51ed2bad9f63d46` (2026-12-18), the head of upstream's `master` on 2026-12-24 |
| Licence | BSD-2-Clause, as upstream's |

### Upstream comparison

- **The fork is Cloudflare's 0.30.2 with changes of its own.** Its 13 commits after the merge base are 12 by `eries <coloredflowers@outlook.com>`, the author of honk, and one by `kaguya` (the fork's pull request #1), which also brings in, squashed, all 17 upstream commits from the merge base to 0.30.2. Against that release's tree the fork changes `quiche/src`, the C header and the workspace's requirement of libc, and nothing else.
- **Size of the diff** against 0.30.2: 4,616 lines added and 365 removed in 25 files. Tests make up most of it; outside them `quiche/src` gains 1,564 lines, 626 of them, tests' included, in `lib.rs`.
- **Authorship:** the pinned commit is unsigned; the 12 before it carry signatures whose keys were not checked. None of the changes was found in upstream's history.

### Changes

Read in full, tests aside:

- **TLS:** a `Config` shared between connections (`&Config` where upstream takes `&mut`), exported keying material, certificate verification against an IP address without SNI, and access to resumption for 1-RTT sessions only.
- **Congestion control:** Brutal (`recovery/gcongestion/brutal.rs`), which sends at a configured rate and raises it by up to a quarter to make up for loss; BBR's parameters made configurable; pacing granularity and loss compensation in the pacer.
- **Receive buffer:** a bound on the separate chunks one stream may buffer, with compaction before the bound closes the connection with `FlowControl`. Upstream has no such bound. honk sets it to 1,024.
- **Sending:** a mode that sends control frames only, a bound on outstanding sent packets with slots reserved for control packets, and per-stream send metadata.
- **Telemetry and tests:** path health, flow-control and datagram-drop counters, and an injected clock.
- **libc** `^0.2.191` in place of `>=0.2.76, <0.2.190`.

### Security-relevant findings

- **Packet protection, the transport parameters' checks, Retry and token code are upstream's.** The new `unsafe` blocks are calls into BoringSSL in `tls/`. The added lines have no `std::process`, `std::env`, file or network access, URL, build-script change or new dependency.
- **Peers are verified.** honk builds its own TLS context (`crates/honk-outbound/src/quic/engine/tls.rs`) with `SslVerifyMode::PEER` and its root store; only a node configured to skip verification gets `NONE`. The IP-address check runs where the server name is an address.
- **A peer's memory cost is bounded** by the receive windows, which honk lets grow to 32 MiB, and the 1,024 chunks per stream. honk only dials QUIC, so the peers are configured proxy nodes and DoQ or DoH3 servers.
- **Brutal takes its rate from the node's configuration,** or the server's receive rate where that is lower, and sends at most a quarter above it.
- **Advisories:** RustSec has none for quiche or octets. cloudflare/quiche has ten GitHub advisories; the newest (GHSA-wcm9-jv39-r963, 2026-11-10) concerns tokio-quiche, which honk does not use, and all are fixed in or before 0.30.2. **Scanners see only the version:** an advisory against a later upstream fix will be reported against 0.30.2 whether or not the fork carries that fix.
- **No drop-in upstream:** honk calls APIs only the fork has (`enable_brutal`, `BbrParams`, `set_max_recv_buf_chunks`, `set_max_outstanding_sent_packets`, the shared `Config`).

## The crates

- **Known advisories.** The RustSec database (rustsec/advisory-db at `b935532`, 2026-12-23), matched by version against honk's Cargo.lock as patch 010 leaves it:

  | Advisory | Crate | Kind | In the firmware |
  |---|---|---|---|
  | RUSTSEC-2026-0620 | curve25519-dalek 4.1.3 | vulnerability (AVX-512 backend) | yes, through boringtun; the backend is x86_64's, on nightly Rust alone |
  | RUSTSEC-2026-0486 | rustix 1.1.5 | unsound (xattr functions) | yes, through honk-io, which uses its io_uring alone |
  | RUSTSEC-2024-0449 | unsafe-libyaml 0.2.11 | unmaintained | yes, through serde_yaml 0.9.34+deprecated, which parses subscriptions |
  | RUSTSEC-2026-0543 | chrono 0.4.45 | unmaintained | yes, for node timestamps and the geodata schedule |
  | RUSTSEC-2026-0574 to -0582 | heapless 0.9.3 | unsound | no (smoltcp, tests) |
  | RUSTSEC-2025-0134 | rustls-pemfile 2.2.0 | unmaintained | no (tests) |

  As upstream ships it, the lockfile also matches RUSTSEC-2026-0649, -0650 and -0659, on serde_json 1.0.154. With -0650 a crafted `vmess://` link in a subscription ends honk, which patch 010 fixes ([its write-up](../patches.md#honk-a-crafted-vmess-link-no-longer-ends-the-process)); honk does not reach the other two. honk-ebpf's lockfile matches nothing.
- **Build scripts.** 37 crates of the firmware set from crates.io have one. None downloads anything (their URLs are in comments and messages); they run the C compiler, CMake (BoringSSL, AWS-LC), `sh` and `make` (jemalloc's configure), `git` (boring-sys's patches) and `rustc -vV`. quiche's registers a cfg for boring 5 and writes nothing with honk's features. honk-core's embeds doona from `HONK_DOONA_DIR` and the eBPF objects from `HONK_EBPF_PREBUILT_DIR`, whose receipts it checks, and takes its commit from `HONK_SOURCE_SHA`.
- **Prebuilt objects:** only for Windows targets (ring's `pregenerated/*nasm*.o` and `*win32n.o`, aws-lc-sys's `builder/prebuilt-nasm`, which it uses only on `windows` x86_64), and winapi's import libraries, which are not in the firmware set.
- **Native code built from source into the binary:** BoringSSL (the fork; also quiche's TLS), AWS-LC (aws-lc-sys 0.46.0, behind rustls for honk-core's own downloads: subscriptions and geodata), ring 0.17.14 (boringtun, the WireGuard node type), SQLite (libsqlite3-sys, bundled) and jemalloc (tikv-jemalloc-sys).
- **Licences.** Read from the `license` field of each crate. The firmware set's 324 external crates are MIT, Apache-2.0 or both (268), Unicode-3.0 (18), BSD-2-Clause and BSD-3-Clause, ISC, Zlib, Unlicense, 0BSD, CC0-1.0/MIT-0 or BSL-1.0 as alternatives, `Apache-2.0 AND ISC` (ring), a conjunction of ISC, Apache-2.0, MIT and BSD-3-Clause terms (aws-lc-sys; its OpenSSL-derived files are Apache-2.0 under its LICENSE) and CDLA-Permissive-2.0 (webpki-root-certs: Mozilla's CA certificates as data). The bundled C carries Apache-2.0 (BoringSSL's LICENSE), jemalloc's BSD-style licence and SQLite's public-domain dedication. All are compatible with honk's GPL-3.0-only; CDLA-Permissive-2.0 is a permissive data licence that is not on the FSF's list.

## doona

| Item | Value |
|---|---|
| Source | `Zakkaus/doona`, tag `v0.1.0-rc.10`, commit `d620618db166a72e99c071fe06d8bedcf2bca705`, AGPL-3.0-only |
| Archive | `doona-0.1.0-rc.10.tar.gz`, sha256 `7ddeb82724ca2f2b4418d46b6dc7f1e1478b9efbece4fc20b709132967f717c2` (`PKG_HASH`) |
| honk's own pin | `.github/ci/pins.env`: `DOONA_VERSION=0.1.0-rc.10`, `DOONA_REVISION=d620618db166a72e99c071fe06d8bedcf2bca705` |
| pnpm | 11.15.1 (doona's `packageManager`), `pnpm-11.15.1.tgz` sha256 `27460629b10111604e7f98882753b53398986820c20e0a065f3a4a5e9e7db71f` (`HASH`); its sha512 equals the registry's `dist.integrity` |

- **The licence is the AGPL's.** honk-core, GPL-3.0-only, embeds the UI and serves it. Section 13 of either licence allows the combination: doona's part stays under the AGPL, whose section 13 asks that whoever uses a modified version over a network be offered its source. The firmware builds doona unmodified, and each edition carries its notices.
- **Two independent lockfiles** (pnpm lockfile 9.0): `pnpm-lock.yaml` (557 packages, importer `.` only) and `apps/lite/pnpm-lock.yaml` (220 packages); `apps/lite` has its own `pnpm-workspace.yaml` and is not part of the root workspace, so the recipe installs each with `--frozen-lockfile`, as doona's release does. Every package resolves from the npm registry with a sha512 `integrity`; there are no tarball URLs, git or directory sources.
- **pnpm's settings** come from `pnpm_config_*` variables; pnpm 11 ignores `npm_config_*` for them (`feed/devel/pnpm.mk`).
- **Install scripts.** pnpm 11 runs a dependency's lifecycle scripts only if `allowBuilds` allows it, and fails an install with an unlisted one (`strict-dep-builds` defaults to true). doona allows `esbuild` and denies `unrs-resolver`; `apps/lite` allows `esbuild` (not in its lockfile) and denies `@astryxdesign/core` and `@astryxdesign/cli`. The one that runs is esbuild's `node install.js`.
- **Fetched outside the lockfile at build time:**
  - pnpm 11 defaults `minimum-release-age` to 1,440 minutes and checks every lockfile entry against it before installing, fetching each package's metadata from registry.npmjs.org. A build therefore needs the registry even with a full store; it refuses packages younger than a day.
  - esbuild's `install.js` checks the platform package the lockfile installed (`@esbuild/linux-arm64` and so on); only if it is missing does it fall back to `npm install` or a download from registry.npmjs.org.
  - If `PNPM_VERSION` differs from doona's `packageManager`, pnpm 11 switches to the named version, downloading it (signature-checked, not hash-pinned by the recipe).
- **Prebuilt binaries run on the build host:** esbuild, rollup (doona) or rolldown (lite), lightningcss and pnpm's own bundled native modules come from npm as binaries, pinned by integrity, not built from source.
- **What the build does:** `pnpm build` and `pnpm -C apps/lite build` run `vite build` with React, React Aria's locale plugin, astryx's StyleX plugin (lite) and doona's own Vite plugins in `tools/`; `tools/package.sh` precompresses with brotli and gzip, adds the licence notices (`tools/notices.mjs`) and writes archives with `SOURCE_DATE_EPOCH`. The Vite configurations and doona's build plugins contain no URL and start no process (only test scripts do); `package.sh` runs node, brotli, gzip and tar on local files. The recipe drops each edition's `fonts/`.
- **The UI itself** requests only paths relative to its origin (honk's native API) and links to daeuniverse.org's manual and the GitHub issue tracker.
- **Advisories** (`pnpm audit` against the npm registry, 2026-12-24): with `--prod`, neither lockfile has one. The root lockfile has 3, all moderate (minimatch 10.2.6 twice, through eslint; semver 6.3.1, through Babel), and the lite lockfile 1 (semver, the same way): development tools, which are not in the bundle honk embeds.
- **Licences of the shipped code** (`pnpm licenses list --prod`): 36 runtime packages for doona (MIT 23, Apache-2.0 8, ISC 2, 0BSD 1, OFL-1.1 2, the fonts) and 34 for lite (MIT 29, ISC 2, BSD-3-Clause 1, `BSD` 1 for css-mediaquery, OFL-1.1 1, a font), all compatible with the AGPL. The development tools' licences were not surveyed; they do not ship.

## bpf-linker

| Item | Value |
|---|---|
| Source | `aya-rs/bpf-linker`, tag `v0.11.0` (lightweight), commit `a85291e0d6112ec86e0331b68779ba07f7a5a1e9` (unsigned), MIT OR Apache-2.0 |
| Archive | `bpf-linker-0.11.0.tar.gz` from codeload.github.com, sha256 `e32948056bd2604cdcc7fb384155feaf52f05512e02f4e8a7368af48e22f30f2` (`PKG_HASH`) |
| crates.io | bpf-linker 0.11.0 (sha256 `61345fbf1de66aa477e7df1d920175ab807ca52bebd00a04b6171c14aff9e4ca`) names the same commit; the recipe does not use it, and its Cargo.lock differs from the tag's (it omits the `xtask` workspace member and the git patch below) |
| honk's own pin | `.github/ci/pins.env`: `BPF_LINKER_VERSION=0.11.0` (honk's CI installs the release binary) |

- **Lockfile:** 137 packages: 134 from crates.io, each with a checksum, 2 path crates (bpf-linker, xtask) and 1 git package: compiletest-rs from https://github.com/Manishearth/compiletest-rs at `02b122626320f562914710bada39e637f051c7bb`, through `[patch.crates-io]`, a dev-dependency. The recipe builds with `cargo install --locked` and the feature `llvm-23`.
- **LLVM bindings:** llvm-sys `231.0.0-rc2` (checksum `f4c1483ca6adf171adb0b49d3d9f380e52d68548623a70d8d6b1e266818e4d94`), a release candidate of llvm-sys's LLVM 23 line, with `disable-alltargets-init` and `no-llvm-linking`, so its build script returns before looking for `llvm-config`. bpf-linker's own build script links the shared LLVM of `LLVM_PREFIX`, which the recipe makes rustc's own (upstream-rust D4). llvm-sys 211.0.0 and 221.0.1 are in the lockfile for the other features and are not built.
- **Nothing is downloaded by the build scripts:** bpf-linker's looks for the shared LLVM; llvm-sys's exits early.
- **Advisories:** RustSec and OSV match rustix 1.1.3 (RUSTSEC-2026-0486, unsound), reached only through tempfile from the dev-dependency rustc-build-sysroot; it is not built.
- **Role:** it runs on the build host and produces the eBPF objects honk loads into the kernel, so a compromised linker could alter those programs. Newer releases exist (0.11.1, 0.12.0, 0.13.0); the recipe follows honk's pin.

## honk's own downloads at run time

Not part of the forks, but inputs to the running firmware: honk-core fetches subscriptions from their configured URLs with an HTTP client of its own (`marked_http.rs`: hyper over rustls and AWS-LC, the platform verifier). With the native API enabled, it updates geodata by default daily at 03:00 local time plus a random delay of up to an hour, from `raw.githubusercontent.com/MetaCubeX/meta-rules-dat` with `fastly.jsdelivr.net` as fallback, checking each file against a sha256 published beside it on the same host: that detects corruption, not a compromised source. The files land in honk's data directory, which the firmware keeps on the data disk while it is mounted and in RAM otherwise (honk-datapath D5). The default connectivity check is `https://www.gstatic.com/generate_204`.

## Conclusion

**Accepted, with conditions.** Every input is pinned: tag archives by hash, crates by checksum, the forks by full commit, npm packages by sha512. The boring-sys fork is upstream's 5.2.0 package, byte for byte, with BoringSSL as upstream published it, plus about 90 lines of client hooks that only honk's REALITY client calls and that fail closed. The quiche fork is Cloudflare's latest release with some 1,560 lines of honk's own, which leave packet protection alone and bound what a peer can make honk buffer. What remains is trust in honk's own author for those lines, which upstream has not reviewed, and a BoringSSL from May 2026 that cannot move until the fork is rebased. There is no upstream alternative: honk calls APIs only the forks have, and its `[patch]` puts the patched BoringSSL in every build.

Conditions:
1. **Build only from the pinned artifacts:** keep `PKG_HASH` and `--locked` (`feed/devel/cargo.mk`), change its lockfile only by a patch of the series, which names version and checksum, and keep doona's `--frozen-lockfile`.
2. **Keep the git pins fetchable:** keep `$(DL_DIR)/cargo`, or mirror `Glassyiris/boring-sys` and `Glassyiris/quiche`. The boring-sys commit is reachable only from a non-default branch of a repository its owner can delete.
3. **Track quiche by hand:** compare every cloudflare/quiche advisory and release with the fork's branch, since scanners match only the version the fork claims.
4. **Trust the QUIC peers:** Hysteria2, TUIC and Juicity nodes and DoQ or DoH3 servers can make honk hold up to 32 MiB of a connection's data; use only nodes and servers you trust.
5. **Keep the doona recipe's pnpm settings:** the store passed as `pnpm_config_store_dir`; the lite edition installed explicitly with `pnpm -C apps/lite install --frozen-lockfile`; `PNPM_VERSION` equal to doona's `packageManager`. The build needs registry.npmjs.org for metadata either way.
6. **Watch BoringSSL and boring releases** for security fixes; one that matters means rebasing the fork, or patching the vendored BoringSSL here.
7. **honk's geodata auto-update stays as honk ships it** (decided 2026-11-13). Rules that use geodata rest on MetaCubeX/meta-rules-dat, whose published sha256 detects corruption only; other sources, or none, would be a new decision.
8. **Drop patch 010** once honk's own lockfile holds serde_json 1.0.157 or newer.
9. **Re-review on every honk upgrade,** and on every doona, pnpm or bpf-linker bump (below).

## Re-check on upgrade

1. **honk's `Cargo.toml`:** are the git sources still the same owner's two repositories? Note the new revs and any new git source; are boring, boring-sys and tokio-boring still pinned exactly?
2. **honk's `Cargo.lock`:** every crates.io package has a `checksum`; every git source carries the full rev; count crates.io, git and path packages; rerun `cargo tree --locked -e normal,build` with the recipe's features for `aarch64-unknown-linux-musl` and `x86_64-unknown-linux-musl`.
3. **boring-sys base:** download the crates.io package of the new version, compare its sha256 with the crates.io index and its tree with the fork's baseline commit (`diff -r`); follow its `.cargo_vcs_info.json` to cloudflare/boring's tag and that tag's BoringSSL submodule, and compare `deps/boringssl` with that BoringSSL commit.
4. **boring-sys changes:** diff the baseline against the pin; only `patches/` and the apply line in `build/main.rs` may change. Read the patch in full; check that it still applies after `boring-pq.patch`; check the build script still fetches nothing and the package holds no binaries.
5. **honk's REALITY caller:** the key still comes from `RAND_bytes` per connection, the callback still seals once and aborts on failure, and `verify_server_certificate` still checks the HMAC; look for any other caller of the hooks.
6. **quiche fork point:** find the merge base with cloudflare/quiche's `master` and the latest upstream release whose changes the fork holds; has upstream taken a fork change (then prefer upstream)?
7. **quiche changes:** diff the old pin against the new one, or the fork against the upstream release it holds. Packet protection, the transport parameters' checks, Retry and tokens, manifests and build scripts must stay upstream's; search added non-test lines for `unsafe`, `extern`, `std::process`, `std::env`, `std::fs`, URLs and new dependencies; read `tls/`, `recv_buf.rs`, the flow control and the recovery code in full.
8. **quiche advisories:** list cloudflare/quiche's GitHub advisories and the RustSec entries for quiche and octets; confirm each fix is in the pin; list the upstream commits the fork lacks.
9. **All crates:** RustSec for honk's, honk-ebpf's and bpf-linker's lockfiles; classify each match as firmware or lockfile-only with `cargo tree`, and read who can feed the affected code: a subscription and the nodes in it are a provider's; check the licences and build scripts (downloads, processes, prebuilt objects) of crates new to the firmware set.
10. **doona:** the tag's commit equals honk's `DOONA_REVISION`; its licence; both lockfiles resolve only from the registry with sha512; `allowBuilds` unchanged, or new entries reviewed; `pnpm audit` for both lockfiles, with the paths of any match; `packageManager` equals `PNPM_VERSION`; the build tools and Vite plugins still contain no URL or process start.
11. **pnpm:** the new tarball's sha512 equals the registry's `dist.integrity`; reread its defaults for `strict-dep-builds` and `minimum-release-age` and which environment variables it honours.
12. **bpf-linker:** the version equals honk's `BPF_LINKER_VERSION`; the tag archive's commit equals the crates.io package's `.cargo_vcs_info.json`; every crates.io package has a checksum; the llvm-sys version's LLVM major equals rustc's; the build scripts still fetch nothing.
13. **honk's run-time sources:** the geodata defaults, the connectivity-check default, and any new download path; is the Clash API still left out?

## Not verified

- **No traffic capture and no hostile peer.** The REALITY hooks and the fork's flow control were read, not exercised against a malicious server; quiche's own tests did not run.
- **BoringSSL after the pin** was checked by commit subject only.
- **Commit authorship cannot be proven:** the boring-sys commits and the pinned quiche commit are unsigned, the signing keys were not checked, and GitHub's mapping of identities to accounts was taken as reported.
- **Licences** were read from manifest fields, not from the licence texts, apart from BoringSSL's, aws-lc-sys's, jemalloc's and SQLite's.
- **doona's Linux-only platform packages** were not unpacked, and the built bundles were not inspected.
- **pnpm's registry signature and provenance** were not verified; only its sha512 was compared.
- **What `-Zbuild-std=core` fetches** for the standard library's lockfile, and whether `cargo install --locked` fetches bpf-linker's git dev-dependency, were not checked.
- **Whether the private configuration enables the native API**, and with it the geodata updates, was not checked.
