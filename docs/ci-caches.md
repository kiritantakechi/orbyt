# CI caches

CI caches reuse expensive build outputs across workflow runs—toolchains, upstream tarballs, per-language compiler objects, patched QEMU/Pebble store paths, and the Python test environment. Cache keys derive purely from content hashes of their exact inputs rather than manual version numbers.

| Cache | Key command | Saved by |
|---|---|---|
| Shared toolchain archive | `just toolchain-key` | `host`, on every run (consumed by all `firmware` jobs) |
| Source downloads (`dl/`) | `just download-key` | `firmware` jobs whose full build succeeded |
| Per-stage compiler cache | `just compiler-cache-key` | `host` (when compiling) and each board's `firmware` job |
| Emulator (QEMU, Pebble, test signing tools) | `just emulator-key` | `host`, whenever `flake.lock` or `patches/{qemu,pebble}/` changes |
| Python test virtualenv | `tests/uv.lock` + Python version | Any job encountering a cache miss after building the environment |

## Toolchain archive

`scripts/toolchain-key.sh` hashes strictly the inputs that affect the board-neutral host and cross toolchains:

- runner CPU architecture;
- patched contents of `openwrt`'s `tools/`, `toolchain/`, and `target/linux/generic` (source of kernel headers, matching and superseding `toolchain/Makefile`'s own input check in openwrt patch 0014);
- `openwrt`'s top-level build infrastructure (`rules.mk`, `include/`, and `scripts/`), which pins host Rust and governs stamp generation;
- `lang/golang` in the `packages` feed;
- active `CONFIG_*` and `# CONFIG_* is not set` option lines of the board-neutral seed composition (ignoring comment edits);
- target and subtarget Makefiles (`target/linux/rockchip/Makefile` and `armv8/target.mk`), which select architecture, baseline CPU, and `KERNEL_PATCHVER` without depending on `image/` device definitions;
- Nix build-environment store paths (`ORBYT_BUILD_INPUTS`, `inputsId` in `nix/build-tools.nix`);
- `scripts/toolchain-build.sh`, `scripts/toolchain-pack.sh`, and the shell library modules they load.

Consequently, updates to `packages` (outside Go), `luci`, device packages, or test-only tooling hit the cached toolchain directly. `toolchain-build.sh` materializes the top-level compile stamp checked by `make world`, and `toolchain-pack.sh` rejects archives missing that stamp so `firmware` jobs never recompile toolchain components.

### Attested GHCR fallback

Runs on `main` publish every newly built (or unarchived) toolchain key as a public OCI artifact at `ghcr.io/<owner>/<repo>/toolchain:<key>` containing `toolchain-cache.tar.zst`. Unlike GitHub Actions caches, GHCR packages are not subject to the 10 GB LRU cache quota and remain readable without authentication by pull requests and forks.

When a `host` or `firmware` job misses the Actions cache, `just toolchain-pull` fetches the matching GHCR artifact and verifies via `gh attestation verify` that it was attested by `.github/workflows/build.yml` running on `refs/heads/main` on GitHub-hosted runners. Only `toolchain-publish` (restricted to `main` pushes and performing zero compilation) holds `packages: write`. Any unverified registry artifact is ignored with a warning, causing `host` to compile the toolchain from source. Override the registry endpoint for local testing via `ORBYT_REGISTRY` (for example, `localhost:5000`).

## Source downloads (`dl/`)

`dl/` caches tarballs and Git archives fetched by OpenWrt's `make download` alongside Cargo crates, Go modules, and npm tarballs verified against package lockfiles. `scripts/download-key.sh` hashes every file declaring external sources: `upstream.lock`, `patches/`, `feed/` Makefiles and patches, and `crates/Cargo.lock`. Because Actions cache keys are immutable once written, only a passing `firmware` build saves a new `dl/` cache; builds following a failure restore via prefix fallback from the most recent prior cache.

## Per-stage compiler caches

Each compilation stage (`host`, `r4s`, `r6s`) maintains an isolated `$ORBYT_WORKDIR/compiler-cache` containing `ccache/` (C/C++), `go-build/` (Go), and `sccache/` (Rust), keyed by `<stage>-<ccache-conf-hash>-<run-id>` (`scripts/compiler-cache-key.sh`, hashing non-comment settings of `config/ccache.conf`).

After each build, `scripts/build.sh` reports hit/miss statistics across all three caches (counting newly written Go action entries directly). `ccache` fingerprints compilers via OpenWrt's `CCACHE_COMPILERCHECK` command output rather than binary `mtime`, so unpacked toolchains hit existing `ccache` entries cleanly. To prevent stale object accumulation across compiler upgrades from exhausting the repository quota, CI sets `ORBYT_COMPILER_CACHE_TRIM=1` to evict entries untouched during the current build (~1.4 GB compressed per board), whereas local developer workstations share one untrimmed cache up to `max_size` (4 GB).

## Emulator store paths

Because Orbyt patches QEMU (`patches/qemu/`) and Pebble (`patches/pebble/`), public Nix binary caches do not carry them. On a cache miss against `just emulator-key`, `host` builds `.#emulator`, exports its closure via `nix copy --to file://`, saves it to the Actions cache, and uploads it as a run artifact so `system-test` and `drill` jobs starting hours later never suffer mid-run LRU eviction or recompile QEMU.

## The quota

GitHub repositories share a 10 GB Actions cache quota. One complete active cache set across two boards consumes roughly 8 GB (~0.6 GB toolchain archive, ~2 GB per board compiler cache, ~0.6 GB host compiler cache, and ~2.7 GB `dl/`).

To protect `main`'s caches from eviction when feature branches or pull requests run concurrently (GitHub allows branches to read `main`'s caches, while total repository usage past 10 GB triggers global LRU eviction):

- `firmware` jobs restore the toolchain archive last so its access timestamp stays newest;
- non-default branches check available headroom via `just cache-room` before saving `dl/` or compiler caches, accounting for all concurrent board savers (`ORBYT_CACHE_SAVERS`), and skip saving optional caches whenever total usage would exceed 10 GB (always saving the run's toolchain archive so downstream `firmware` jobs succeed, while `main` retains durable copies in GHCR);
- on `main`, jobs always save fresh caches, and the `caches` job (`just cache-prune`) retains only the newest cache per stage on the ref while deleting all caches belonging to closed pull requests and deleted or merged branches (detecting squash/rebase merges via pull-request head SHA matching as well as commit ancestry).

If transient overlap during a `main` run exceeds 10 GB before `caches` prunes older entries, LRU eviction drops the `host` compiler cache first—the least recently accessed cache whose loss costs only compilation time on a future cold toolchain build.

## Trust model and recovery

Actions caches (unverified Nix store closures in `emulator` and object files in `compiler-cache`) are trusted within the repository's workflow boundary, whereas public GHCR toolchain artifacts require cryptographic SLSA attestation from `main`. If a compromised dependency or action ever executes in a cache-writing job, purge all Actions caches (`gh cache delete --all`), delete any affected `toolchain` package versions in GHCR, and trigger a clean cold build on `main`.
