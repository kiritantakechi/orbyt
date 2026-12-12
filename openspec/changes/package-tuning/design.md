# Design

## Context

- `TARGET_CFLAGS` of a board's build end with `-fno-caller-saves -fno-plt -O3 -mcpu=<board>` (toolchain-o3, board-model D2); `include/package.mk` adds LTO and gc-sections, `include/hardening.mk` RELRO and RELR to a package's flags. The toolchain every board shares is built without a board's `-mcpu`.
- Rust packages use the packages feed's `lang/rust`: `rust-values.mk` hands cargo a fixed release profile (`opt-level=z`, fat LTO, one codegen unit, `panic=unwind`, overflow checks) and `RUSTFLAGS` without a CPU; their link takes `RUSTFLAGS` alone. OpenWrt's own Rust helpers (`include/rust-values.mk`, which `CONFIG_USE_RUST_TOOLCHAIN` selects and this build does not) pass the link the `-z` options of `TARGET_LDFLAGS`.
- Go packages take `GOARM64` from `CONFIG_CPU_TYPE` (`golang-values.mk`), which is `generic` for rockchip/armv8.
- In the image of 2026-12-12 (R4S, dev), every dynamically linked program and library packs its relative relocations, but the five Rust programs (honk-core 59,247 RELA relative relocations, netavark 14,232, netavark-dhcp-proxy-client 9,424, einat 4,077, aardvark-dns 2,054) and libstdc++ (2,417).

## Goals / Non-Goals

**Goals:**
- Rust and Go packages compiled for the board as its C packages are.
- Shared libraries' calls of their own functions bound at build time, where nothing relies on replacing them.
- Every program and library packs its relative relocations.

**Non-Goals:**
- Profile-guided optimization, of C, Rust or Go: it needs profiles of real workloads on the boards.
- Tuning past what the compiler options give: a different allocator, a different panic strategy.

## Decisions

### D1. Rust crates follow the C's level and CPU

Packages patch 0040 derives the release profile's opt-level and `-Ctarget-cpu` from `TARGET_CFLAGS` as the package sees them, deferred, so a package that lowers its C's level (`TARGET_CFLAGS += -O2`, the `-O3` opt-out of `docs/optimization.md`) lowers its Rust's too. The level is rustc's name for GCC's: 0 to 3, s and z as they are, 3 for `-Ofast`, 1 for `-Og` and `-O`; flags without one keep upstream's z. The environment variable overrides a crate's own profile, as upstream's z did.

The CPU is the last `-mcpu`. LLVM names no big.LITTLE pair, so of `cortex-a72.cortex-a53` it takes the LITTLE core, `cortex-a53`: GCC schedules the pair for that class too (`aarch64-cores.def`: the pair's scheduler is `cortexa53`), the in-order core is the one that gains from scheduling, and the big core runs its instructions. rustc 1.100.1 gives `cortex-a72` and `cortex-a53` the same target features (aes, crc, neon, sha2), and `cortex-a76` those of `cortex-a55` and ssbs, which no code generation uses. A feature modifier becomes the target feature of its name, `crypto` being aes and sha2, so a core without crypto (`+nocrypto`) is not given it by the CPU's name. `generic` adds no flag.

The standard library stays the one rust/host builds for the architecture, shared by the boards (board-model D2); under fat LTO its code is compiled with the crate's.

Alternatives considered: the big core (`cortex-a72`): the same instructions, a scheduling model for an out-of-order core that gains little from it. A per-board Rust CPU in the board descriptions: a second name for what `-mcpu` says. Setting the level in honk's Makefile alone: netavark, aardvark-dns and einat would stay at z, and the next Rust package too.

### D2. Calls within a shared library bound at build time, for the packages alone

Openwrt patch 0060 adds `CONFIG_USE_NO_SEMANTIC_INTERPOSITION`, which `include/package.mk` turns into `-fno-semantic-interposition` for C and C++, as it turns `CONFIG_USE_LTO` into LTO's flags; `config/toolchain.seed` sets it. GCC then binds a shared library's calls of the functions it exports itself at build time and may inline them: what it does in a program (PIE) already. A weak definition stays replaceable, and calls from other objects are resolved at load time as before.

It is a package option, not an optimization flag of the configuration: `CONFIG_TARGET_OPTIMIZATION` and `CONFIG_EXTRA_OPTIMIZATION` reach the toolchain's libraries, and the latter the kernel. musl keeps `malloc`, its siblings and a few variables replaceable on purpose (its `dynamic.list`), and libstdc++ its `operator new`; the kernel is no shared object, so the flag would do nothing there. A package whose library must stay replaceable from within opts out with `PKG_BUILD_FLAGS:=semantic-interposition`, registered in `docs/optimization.md` as LTO's opt-outs are. The option joins the symbols a package's prepared stamp hashes (`TARGET_FLAGS_DEPENDS`, openwrt patch 0011), so turning it on or off builds every package anew. A kept tree's first build of this change does so, and with that also builds Rust's and Go's packages with the new `rust-values.mk` and `golang-values.mk`, which their own stamps do not hash.

Alternatives considered: the flag in `CONFIG_TARGET_OPTIMIZATION`, filtered out of musl's and GCC's builds by patches of theirs: two patches to keep it from where it must not go, instead of one that puts it where it belongs. `-Wl,-Bsymbolic-functions`: binds at link time, so the compiler still inlines nothing, and it breaks pointer equality of functions between a library and a program that takes their address.

### D3. Rust links pack their relative relocations

Packages patch 0039 passes the `-z` options of `TARGET_LDFLAGS` to the Rust target link as link arguments, as OpenWrt's own helpers do (`RUSTC_TARGET_LINK_ARGS`, openwrt 32f1c26eb631): `-zpack-relative-relocs`, and `-znow -zrelro`, which rustc passes already. A packed table is a few kilobytes where honk-core's RELA table is 1.4 MB, which the loader reads and applies at every start.

libstdc++ stays as it is: GCC's own build links it without `TARGET_LDFLAGS`, and passing them would change the toolchain every board shares for 58 KB of relocations. The test exempts it by name.

### D4. Go for the board's cores

Packages patch 0041 takes the cores from the last `-mcpu` of `TARGET_CFLAGS`, which is `CONFIG_CPU_TYPE` unless the optimization flags name another, without its modifiers. A big.LITTLE pair takes the lower level of its cores; a core the lists do not name gives v8.0, as an unknown CPU type did. The R6S (Cortex-A76 and A55) gets v8.2: the compiler emits LSE atomics instead of testing for them at every atomic operation. The R4S stays at v8.0.

### D5. The flags as a package sees them, in the manifest

The top-level `TARGET_CFLAGS` the manifest records (`cflags`) are the configuration's; what `package.mk` adds, and what Rust and Go packages get, only a package's own makefile evaluates. `scripts/build.sh` evaluates them as it does the kernel's flags: `TARGET_CFLAGS` in `package/utils/ucode` (`package_cflags`), `CARGO_PKG_CONFIG_VARS` in honk's package, from which the release opt-level and `RUSTFLAGS` (`rust_opt_level`, `rustflags`), and `GO_ARM64` in tailscale's (`goarm64`). The fields are optional in the tests' model, so a manifest of a build before them, such as a drill base's, still reads.

The relocations are read from the image itself: every 64-bit ELF file of slot A's root filesystem, by its program headers, as `orbyt_tests.model.elf` reads a program's needed libraries for the test app's image.

### D6. What stays out

- **mold's `--icf=safe`**: it folds only functions whose address no object takes, which it learns from LLVM's `.llvm_addrsig` sections; GCC writes none, so it folds nothing in this build (mold's manual). GCC's own identical-code folding (`-fipa-icf`, on from `-O2`) works across the whole program under LTO already.
- **`-fipa-pta`**: off at every level in GCC, costly in time and memory under whole-program LTO, and with a record of wrong code together with `-flto` (GCC PR 101949, git miscompiled with GCC 11.2), for gains GCC does not claim.
- **Rust's `panic=abort`**: honk catches panics on purpose (`catch_unwind` around a dial, an nfqueue callback, the DNS listener; tokio's task joins), so that one connection's bug ends that connection, not the proxy. OpenWrt's own Rust helpers default to abort: if the build moves to them, honk keeps unwind.
- **Rust without overflow checks**: OpenWrt keeps them in release builds; a wrapped length in a proxy is worse than a panic that its unwind contains.
- **mimalloc for honk**: honk links jemalloc already (its `jemalloc` feature); the other Rust programs are not on a data path.
- **Go's PGO**: tailscale and cloudflared ship no `default.pgo`, and profiles of their own need workloads on the boards.

## Risks / Trade-offs

- [A library a program overrides by symbol, from within the library] → the library's own calls no longer reach the override. GCC's contract is that an interposing function behaves as the one it replaces; no package of the image relies on more, and a package that does opts out (D2).
- [Larger Rust programs] → opt-level 3 grows honk-core by 42 % (30.2 to 42.9 MB) and the R4S's root filesystem by 7.9 %, which then fills 6.5 % of its 1 GiB partition, so no size gate is set (`docs/optimization.md`, image sizes).
- [Other UB-indicative warnings] → GCC inlines a library's calls of its own functions now, so it finds other paths: on the R4S, libmd's SHA-1 code in ucode's digest module warns twice and two reviewed warnings went. The register follows the build, as it did for `-O3` (quality/undefined-behavior).
- [A miscompilation that only the new flags expose] → every package is compiled anew and every system test runs on the result; a package that fails opts out, in its own Makefile, as for LTO.
- [Cold host stage] → `lang/rust` and `lang/golang` change, so CI's host stage misses its cache once.
