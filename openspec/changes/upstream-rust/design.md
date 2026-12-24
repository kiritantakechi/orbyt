# Design

## Context

Until now a Rust package was built by the packages feed's `lang/rust`, a host package: it compiled LLVM and rustc from source for the target, installed the target's standard library with them, and was part of the toolchain the boards share (build-acceleration D2). Patches of the packages series worked on it. OpenWrt's main branch now has Rust itself, and the feed's is gone.

OpenWrt's defaults differ from what the packages here were built with: the opt-level is `z` for any configuration, the CPU is the architecture's baseline, a panic aborts at once and without a message, and programs share one `libstd.so`.

## Goals / Non-Goals

**Goals:**
- The Rust packages built as upstream builds its own, on its makefiles, so that the next bump finds nothing of this project's beneath them.
- The same programs as before: the C packages' level, the board's CPU, unwinding panics, one static binary each.

**Non-Goals:**
- Rust in the kernel (`CONFIG_KERNEL_RUST`), and the helpers for C projects that OpenWrt builds with it by default (bindgen, cbindgen, corrosion). Nothing in the image needs them.
- Moving honk, doona or bpf-linker, whose pins move together with a review of their own (`docs/supply-chain/honk.md`).

## Decisions

### D1. rustc and cargo are rust-lang.org's

OpenWrt's default is taken: the archives of rustc, cargo, the host's standard library, the library's source and the LLVM tools from static.rust-lang.org, each with its hash in the tree. They land in `staging_dir/host` with the other tools.

Building the compiler from source started from the same publisher's binaries, the bootstrap compiler of the version before, so it trusted rust-lang.org no less, and took hours for a compiler that differs in no way the packages need. `CONFIG_RUST_TOOLCHAIN_BUILD` stays there for whoever wants it.

The version is OpenWrt's too, 1.99.1 at the new pin, while the newest is 1.100.1 and honk's CI builds with 1.100.0. 1.99.1 compiles every Rust program here, honk among them, and its LLVM is the 23 that bpf-linker 0.11.0 has bindings for. A patch to a newer version would carry the hashes of the archives for every host, and be written anew at each move of OpenWrt's.

The toolchain the boards share is now the cross toolchain, the host tools with Rust among them, and Go. Its record names no Rust library, as it holds none for a target, and its archive carries the installed tools and the stamps of the build directories, not the directories.

### D2. The standard library is the board's, static, and unwinds

`libstd-rust` builds the target's standard library as a package of each board, with the flags its Rust packages take (openwrt patch 0074): the last `-O` of the configuration and the LITTLE core of its `-mcpu`. Before, it was compiled once with the shared toolchain, for the architecture's baseline.

A program links the parts of the library it uses (`CONFIG_RUST_PREFER_DYNAMIC` off). The shared library would need LTO across a `.so`, which is an unstable option of rustc, and the image's few Rust programs do not repay it.

A panic unwinds (`CONFIG_RUST_PANIC_UNWIND`, openwrt patch 0075). honk catches a panic at a connection's edge, and with OpenWrt's abort one bad connection would end the proxy.

### D3. Crates come by the lockfile

OpenWrt's packages build offline from a tarball of vendored crates, made by its download step and kept on its source mirror, with a hash in the Makefile. The mirror has none of this project's, and the hash is of an archive the build itself packs, which follows the version of the tool that packs it. The packages here let cargo fetch the crates instead, `--locked`: Cargo.lock names each with its hash, and `CARGO_HOME` is in the download directory, so that a rebuild fetches none. `feed/devel/cargo.mk` says so once for the four packages. honk's eBPF programs, which have a second lockfile and compile `core` from source, are fetched the same way.

### D4. bpf-linker links rustc's LLVM

bpf-linker reads the bitcode rustc writes, so it must link an LLVM no older than rustc's. The feed's Rust was patched to install the static libraries of the LLVM it had built. rust-lang.org's rustc comes with its LLVM as a shared library, the BPF backend included, and bpf-linker's build links it: the recipe gives it a directory with the library under the name it looks for. It is the very library rustc writes the bitcode with, so the two cannot differ.

nixpkgs' LLVM, which compiles the C BPF programs, follows nixpkgs and may be older than rustc's.

## Risks / Trade-offs

- [bpf-linker loads the library from `staging_dir/host/lib` at run time] → it is a tool of the build alone, and its run path names that directory, which the toolchain's archive restores in place.
- [cargo fetches crates during the build] → as before; a firmware job's download cache holds them.
- [The programs' sizes and speed change with the standard library's flags] → `docs/optimization.md` records the sizes; the suites run on both boards.
- [A new toolchain] → every package compiles anew on both boards, once.
