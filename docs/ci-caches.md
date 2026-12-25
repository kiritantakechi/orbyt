# CI's caches

What a run builds once is kept for the runs after it: the toolchain, the sources, what the compilers built, the emulator and the tests' Python environment. No key carries a version number: what changes a cache's contents changes its key.

| Cache | Key | Saved by |
|---|---|---|
| The toolchain's archive | `just toolchain-key` | `host`, always: the run's firmware jobs need it |
| The sources (`dl/`) | `just download-key` | a firmware job whose build passed, and with it fetched every source |
| A stage's compiler cache | `just compiler-cache-key` | `host` when it built, and each board's firmware job |
| The emulator's QEMU and Pebble, and the tests' signing tools | `just emulator-key` | `host`, when their inputs changed |
| The tests' Python environment | the lock and the Python version | any job whose restore missed, once it has built the environment |

## The toolchain

The archive's key depends only on what the toolchain is made of (`scripts/toolchain-key.sh`):

- the runner's architecture;
- openwrt's `tools/` and `toolchain/`, and `target/linux/generic`, whose files the toolchain's kernel headers come from (every kernel version's, a superset of what the toolchain's own record covers, patch 0038);
- openwrt's build files and scripts whole, `rules.mk`, `include/` and `scripts/`, which the makefiles of the host tools and the toolchain include, some through variables, and run, which pin the Rust that `tools/` installs, and which name the stamps of the host builds;
- the packages feed's `lang/golang`;
- the options of the board-neutral configuration composed from the profile's seeds, set or not set; a seed's comments stay out of it;
- the makefiles of the target and subtarget that configuration selects, `target/linux/rockchip/Makefile` and `armv8/target.mk`, which name the architecture, CPU type, features and kernel version the toolchain is built for; the devices are defined elsewhere;
- the build environment's fingerprint, `ORBYT_BUILD_INPUTS`: the store paths of the build packages and the build profile (`inputsId` in `nix/build-tools.nix`);
- the two scripts that build and pack the archive, `toolchain-build.sh` and `toolchain-pack.sh`, and the library modules they load.

So a change of the packages or luci SHA alone, or of the test environment's tools, still finds the toolchain.

`toolchain-build` builds the toolchain's compile stamp, which `make world` checks and `toolchain/install` never writes, and `toolchain-pack` refuses an archive without it: no board's build compiles the toolchain again on top of the cached one.

### In the registry

Main's runs keep each toolchain archive they build, or restore without the registry holding it, as an OCI artifact of the repository's package registry: `ghcr.io/<owner>/<repository>/toolchain:<key>`, its one file `toolchain-cache.tar.zst` (toolchain-registry D1). The registry evicts nothing: a key main's build published stays there, whatever the actions cache lost. The package is the repository's and takes its visibility, public, so every run, a fork's too, reads it without a login, and a public package's storage is free.

A host stage whose cache lacks its key takes the archive from there, and so does a firmware job whose cache lost it since (`just toolchain-pull`), but only after `gh attestation verify` finds it attested by a run of `.github/workflows/build.yml` on `refs/heads/main`, on GitHub's runners (toolchain-registry D2). Writing to the registry takes `packages: write`, which only `toolchain-publish` has, and it runs on main's pushes alone; a branch's or pull request's toolchain stays in its own actions cache. An archive under a key without that attestation is left alone, with a warning on the run, and the host stage builds the toolchain: whoever might have written it, it never reaches a build.

The tags are never pruned: each is a key, about 0.6 GB, which no run asks for again once its inputs change. Should an archive have to go, delete its version in the package's settings (the repository's Packages, `toolchain`); a run then builds that key anew and main's publishes it again. `ORBYT_REGISTRY` names another registry host for a trial, such as a local one (`localhost:5000`).

## The sources

The download directory holds what OpenWrt's `make download` gets, a package's archives and git checkouts, and what a package's own build fetches: crates, Go modules and npm packages, each checked against its lockfile. Its key covers every file of this repository that names one (`scripts/download-key.sh`): `upstream.lock`, whose trees name their packages' sources, the patches to them and the feed's own, which move a source or a lockfile, the feed's makefiles, and `crates/Cargo.lock`. A cache under a key is never written again, so only a build that passed, and so fetched everything, saves one. After a build that failed, the next starts from the newest cache of another key.

## The compiler caches

Each stage keeps one compiler cache, `$ORBYT_WORKDIR/compiler-cache` with ccache's, Go's and sccache's entries, keyed by the stage (`host`, or the board, whose packages no other board's build compiles alike), then the hash of `config/ccache.conf`'s settings, which can decide whether a ccache entry can hit, then the run ID (`scripts/compiler-cache-key.sh`); the file's comments set nothing and stay out of the key. Go's and sccache's entries name their compiler themselves.

Each stage's compiler cache holds every language: ccache for C and C++, Go's build cache, and sccache for Rust packages. A host build whose inputs changed only in part is served from its cache. The trim drops ccache's entries by their last use and the others by modification time: sccache refreshes an entry on every hit, Go only one more than an hour old, so Go's cache keeps the hour before the build as well. Each build reports what every cache served: ccache's and sccache's statistics, and how many packages Go compiled anew, counted from the action entries it wrote during the build (Go keeps no statistics, and writes an entry only for an action it ran).

ccache identifies OpenWrt's compilers by what they report, as OpenWrt's `rules.mk` has it check them (`CCACHE_COMPILERCHECK`, OpenWrt e7268ea): the version line, which carries the hash over `toolchain/`, the target machine, the option defaults, and the toolchain directory's name. `toolchain-unpack` gives the restored toolchain fresh mtimes on every run, which ccache's default check would take for a new compiler, and a toolchain built again from the same `toolchain/` stays the same compiler to it. The cache's own settings are `config/ccache.conf`, linked into its directory by `link_tree`, and its key follows them.

A new compiler leaves every target entry of the old one behind: left alone, each board's cache would grow to its `max_size`, and the two past the quota. In CI `scripts/build.sh` therefore drops what the build did not use (`ORBYT_COMPILER_CACHE_TRIM`), so each board's ccache holds one build, about 1.4 GB compressed. Locally both boards share one cache, which keeps everything up to `max_size`, 4 GB of compressed entries.

`scripts/build.sh` prints the compiler caches' statistics of each build (OpenWrt's own go to its silenced output) and the CPU, since runners differ (an Intel Xeon 6973P-C and AMD EPYCs of three models among them).

## The emulator

The emulator's QEMU and the tests' ACME server, Pebble, carry patches (`patches/qemu/`, `patches/pebble/`), so no binary cache has them. The host stage builds them once, as the flake's `emulator` package, when no cache holds it under its key, their inputs (`flake.lock` and the patches), and saves its store paths as a binary cache directory (`nix copy --to file://`). Built or restored, that directory is also an artifact of the run, for the run's own jobs: the test jobs start hours after the host stage, when the quota may have evicted the cache. Every job that emulates imports the store paths without signatures, from its own run only, before its dev shell starts, which then builds nothing.

## The quota

The total cache quota for a GitHub repository is 10 GB.

One set of caches takes about 8 GB of it with two boards: the toolchain archive 0.6 GB (Go and Rust included), each board's compiler cache 2 GB, the host stage's 0.6 GB, and the download cache 2.7 GB.

Each run saves a new compiler cache per board, and one for the host stage when it builds (their keys include the run ID), and a new download cache or toolchain whenever their inputs change: `upstream.lock` and what else names a source (below), and the toolchain's key. Beyond the quota GitHub evicts the least recently used cache: the firmware jobs restore the toolchain last, so that a download cache or compiler cache the run supersedes goes before it, and the `caches` job keeps one set per ref, the current toolchain, the newest download cache, the newest emulator and the newest compiler cache of each stage. A branch's run with toolchain inputs of its own saves another toolchain, which can evict main's within hours: main's runs also keep each toolchain in the registry.

GitHub lets a branch restore the default branch's caches but not the reverse, so a branch's own new caches, past the quota, would evict main's. A run off the default branch therefore saves a compiler or download cache only while the caches present, its own older ones included, and that cache's size on disk stay within the quota (`just cache-room`, before each save, build-integrity D5), and each firmware job asks once for its download and compiler caches together, counted for every board's job (`ORBYT_CACHE_SAVERS`), as the boards' jobs ask while none has saved yet (release-integrity D6). It always saves the toolchain, which its firmware jobs need. A run on main always saves, and its `caches` job then deletes every cache of a branch merged into main, or deleted, and of a pull request that is closed. A branch is merged when the compare API finds it behind main or identical to it, or when a merged pull request's head is the branch's head: a rebase or squash merge, as this repository's pull requests are merged, writes new commits on main and leaves the branch diverged from it. Caches go by id or by ref, never by key alone: a branch's cache can share its key with one of main's.

While a run saves its set beside the one it supersedes, the total passes the quota for a while, and GitHub evicts the least recently used cache, such as the host stage's compiler cache, saved early in the run and not used since. It is the one cache whose loss costs only time (build-acceleration D8): the next host stage that has to build starts from an empty compiler cache.

## Trust

A cache is trusted as it is: the emulator's store paths are imported without signatures, and a compiler cache serves objects no one rebuilds. The registry's toolchain is not: only main's attestation lets it in. Should a job that saves one have run something untrusted (an action or a dependency later found compromised), delete every cache of the repository (`gh cache delete --all`, or Settings, Actions, Caches), and every version of the registry's `toolchain` whose run built it (an attestation says where an archive came from, not that what built it was sound), and let main's next run build them anew, a cold host stage included.
