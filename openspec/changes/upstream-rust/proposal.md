# Proposal

## Why

On 2026-12-24 the maintainer asked for the upstream sources to be moved again: "再升级一下我们上游吧" (move our upstream up once more). At the heads of that day OpenWrt brings its own Rust: `tools/rust` installs rustc and cargo among the host tools, `include/rust-*.mk` build the packages, and `package/libs/libstd-rust` builds the standard library for each target. The packages feed has dropped `lang/rust`, on which every Rust package of this project was built, and whose patches here moved it to a newer Rust, installed its LLVM for bpf-linker and tuned what it compiled.

## What Changes

- **The pins** of openwrt, packages and luci at the heads of 2026-12-24, the series refreshed on them; the patches upstream has taken, or has made needless, go.
- **Rust from OpenWrt's host tools**: rust-lang.org's own rustc and cargo in place of a compiler built from source, which took most of the host stage's time and 16 GB of a tree.
- **The project's Rust packages** (honk, einat, orbyt-daemons, bpf-linker) on OpenWrt's makefiles. What the feed's patches did for them moves to the openwrt series where it is still needed: the sanitizers at the link, the C packages' level and CPU, and, new, an option to unwind on a panic.
- **Rust at OpenWrt's version**, 1.99.1 at the new pin, moved by the weekly bump with the rest of the tree.
- **The standard library built for each board**, with the board's flags, instead of once for all of them with the toolchain.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `build/ci`: the host stage's key without the feed's Rust directory.
- `build/boards`: the shared toolchain without a Rust standard library.
- `firmware/toolchain`: Rust's level and CPU from the configuration, the standard library's among them.
- `release/upstream-bump`: the report of the other pins without Rust, which `upstream.lock` now holds.

## Impact

- `upstream.lock`; `patches/openwrt`, `patches/packages`.
- `feed/devel/cargo.mk`, new; `feed/devel/bpf-linker`, `feed/net/honk`, `feed/net/einat`, `feed/utils/orbyt-daemons`; `config/toolchain.seed`.
- `scripts/toolchain-build.sh`, `toolchain-key.sh`, `toolchain-pack.sh`, `pin-audit.sh`, `lib/toolchain.sh`, `lib/cache.sh`; `nix/build-tools.nix`, which loses sccache, now a tool of OpenWrt's.
- `tests/build/boards`, `tests/unit`, `tests/fixtures`; the documents that name any of these.
- CI: the toolchain's key moves, so the host stage builds anew, once on the branch and once on `main`, and the full build runs.
