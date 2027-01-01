# Patches

Every patch the project carries or prepares is stored in the repository:
- `patches/openwrt`, `patches/packages` and `patches/luci`: the series applied to the pinned upstream repositories (`just patch`);
- `patches/qemu`: QEMU patches built into the test emulator (`nix/qemu.nix`);
- `patches/pebble`: Pebble patches built into the test ACME server (`nix/pebble.nix`);
- `feed/*/*/patches`: package patches inside Orbyt's own feed, applied by OpenWrt during package builds;
- `docs/upstream`: patches prepared for upstream submission that Orbyt itself does not carry.

No patch, pull request, issue or mail is submitted upstream without the maintainer's explicit authorization. Patches meant for upstream are prepared and documented here so they can be reviewed and submitted cleanly when authorized.

## Scope and generality

Each patch fixes one fault in the component whose code is defective—whether a package, a host tool, the linker or the compiler—in a form that component's upstream can accept directly. Patches do not trade away generality for project convenience: they do not disable features, narrow supported modes, serialize parallel work or paper over root causes, and they preserve compatibility with configurations upstream supports (such as fallbacks for older kernels or legacy key directories). Fixes to host tools or toolchain components live as inner patches under OpenWrt's `tools/<tool>/patches` or `toolchain/<component>/patches-*`, added by a patch in `patches/openwrt`.

`Inappropriate` is reserved for changes specific to Orbyt's architecture or identity, such as its dual-slot A/B disk layout, login banner and service integration.

## Form

Every patch follows the conventions of its target upstream:

- Patches in `patches/{openwrt,packages,luci}`, `patches/{qemu,pebble}` and `feed/*/*/patches` carry `git format-patch` headers exported with `git -c core.abbrev=7 format-patch -N -1 --zero-commit --no-signature`. For the OpenWrt series (`patches/{openwrt,packages,luci}`), commit subjects stay within 60 characters and body lines within 75 characters (excluding trailers), matching OpenWrt's commit checks; backports preserve upstream's commit message and authorship.
- Inner package patches added under `package/**/patches` (as well as `tools/*/patches`, `toolchain/*/patches*` and feed package directories in `patches/packages`) by commits in `patches/{openwrt,packages}` are refreshed with `make package/<name>/refresh` (`QUILT_DIFF_OPTS=-p`, `quilt refresh -p ab --no-index --no-timestamps` against the pinned package source) beneath a `git am` header (`From`, `Date`, `Subject`, commit message and `---`), without an embedded `Upstream-Status` trailer, so the package's own upstream can apply the inner patch directly with `git am`.
- Patches under `feed/net/honk/patches` use Conventional Commits subjects matching honk's history.
- Patched code follows the surrounding file's idioms and C/shell/language conventions rather than introducing foreign patterns.
- Project-authored patches carry `Takechi Kiritan <kiritantakechi@gmail.com>` in `From` and `Signed-off-by`; backports preserve their original authors.

`tests/build/test_upstream_pinning.py` enforces subject and line-length limits, trailer validity and inner package patch refresh formatting.

## Upstream status and ordering

Every patch file carries an `Upstream-Status` trailer using OpenEmbedded's vocabulary:

| Status | Meaning |
|---|---|
| `Pending` | Meant for upstream, not yet submitted |
| `Submitted [<where>]` | Submitted upstream and under review (pull request or mailing list link) |
| `Backport [<source>]` | Backported from upstream or another primary source |
| `Inappropriate [<reason>]` | Specific to Orbyt and not meant for upstream |

In `git format-patch` files, `Upstream-Status` sits in the commit trailers immediately before `---`, where `git interpret-trailers --parse` reads it. In plain quilt diffs, it sits in the patch header before `---`.

Within each directory under `patches/`, patches are grouped by subsystem or package—placing package version updates before patches against the updated version, and `Backport` or `Pending` fixes before project-specific `Inappropriate` customizations on the same package—and numbered contiguously from `0001` with no gaps.

Every `Pending` and `Submitted` patch has a write-up below naming its path, and every write-up corresponds to an existing patch meant for upstream. `tests/build/test_upstream_pinning.py` verifies both directions and enforces section structure and ordering.

## Patches meant for upstream

Write-ups are grouped by patch location in repository series order. Each entry records four sections in fixed order: `Problem`, `Why it matters here`, `What the patch does` (or `What the patches do` when a series commit adds multiple inner patches) and `Verification log`.

## The openwrt series

### build: prepared stamps hash file content and target flags

Patch: `patches/openwrt/0001-build-name-prepared-stamps-after-content-and-target-.patch`, for openwrt/openwrt.

Problem: Package and kernel `.prepared` stamps hash file modification times unless `CONFIG_AUTOREMOVE` is enabled, so checking out identical sources at fresh timestamps invalidates cached host and package stamps. In addition, no stamp records the target compiler flags: changing `CONFIG_TARGET_OPTIMIZATION` or `CONFIG_EXTRA_OPTIMIZATION` leaves previously compiled package objects in place.

Why it matters here: CI unpacks prebuilt host toolchains (including Go and Rust) into fresh checkouts that must remain up to date, and switching target optimization flags in an existing build tree must rebuild every target package cleanly.

What the patch does: `PKG_FILES_MD5` in `include/depends.mk` and the kernel `.prepared` stamp in `include/kernel-build.mk` always use `find_md5_reproducible` to hash file content rather than timestamps. `rules.mk` defines `TARGET_FLAGS_DEPENDS` (`CONFIG_TARGET_OPTIMIZATION`, `CONFIG_DEBUG`, `CONFIG_EXTRA_OPTIMIZATION`), and `include/package.mk` folds those symbols into target package `.prepared` stamp names so flag changes force clean package preparation and compilation.

Verification log: Changing file timestamps on `lang/golang` leaves Go's host `.prepared` stamp unchanged and triggers no rebuild; toggling flags in `config/toolchain.seed` re-prepares and rebuilds all target packages without rebuilding host tools or the kernel.

### download: order-only download prerequisites on prepared stamps

Patch: `patches/openwrt/0002-download-depend-on-a-package-s-source-only-being-the.patch`, for openwrt/openwrt.

Problem: `include/download.mk` declares `$(DL_DIR)/$(FILE)` as a normal timestamp prerequisite of `DOWNLOAD_RDEP` stamps. Whenever a hash-verified archive is downloaded into a fresh download directory after build stamps are restored from cache, `make` sees a newer archive timestamp and rebuilds the package—including multi-minute host builds of Go and Rust.

Why it matters here: CI firmware jobs restore the cached toolchain and host build directories before `make download` populates `dl/`, and board builds must never recompile cached toolchain or host stages (`build/ci`).

What the patch does: Downloaded archives become order-only prerequisites (`| $(DL_DIR)/$(FILE)`) of `DOWNLOAD_RDEP`. Because `.prepared` stamp names already hash the package's `Makefile` (including archive filenames and `PKG_HASH` / `PKG_MIRROR_HASH`), any source change produces a new stamp name while restored stamps remain valid once the archive is present.

Verification log: Updating a source archive's `mtime` past an existing host `.prepared` stamp leaves the host build up to date instead of triggering re-preparation; CI toolchain-cache hits compile zero host toolchain stages.

### kernel: ignore image-pass outputs during the modules freshness scan

Patch: `patches/openwrt/0003-kernel-the-modules-pass-ignores-what-the-image-pass-.patch`, for openwrt/openwrt.

Problem: `Kernel/Make` skips `kbuild` only when no file in `$(LINUX_DIR)` is newer than `.kbuild_<pass>`. Because the `image` pass runs after the `modules` pass and writes `vmlinux`, `vmlinux.symvers`, `System.map` and `arch/$(LINUX_KARCH)/boot`, the next build's `modules` pass always sees files newer than `.kbuild_modules` and relinks the entire kernel and BTF data on every incremental build.

Why it matters here: Incremental builds with no kernel changes otherwise spend several minutes relinking `vmlinux` and regenerating BTF.

What the patch does: `include/kernel-defaults.mk` defines `KERNEL_MAKE_OUTPUTS_modules` (`vmlinux`, `vmlinux.symvers`, `System.map`, `arch/$(LINUX_KARCH)/boot`) and prunes those image-pass outputs from the `find -newer` check in `Kernel/Make`.

Verification log: Running `make target/linux/compile target/linux/install` twice without kernel changes leaves both `.kbuild_modules` and `.kbuild_image` untouched on the second run, while touching a module source file (`net/sched/act_csum.c`) rebuilds the module and updates the stamps.

### build: prefix host build stages in BUILD_TIME_LOG

Patch: `patches/openwrt/0004-build-time-log-host-build-stages-as-host-stage.patch`, for openwrt/openwrt.

Problem: `include/host-build.mk` logs `BuildTimeLog` events under bare stage names (`prepare`, `configure`, `compile`, `install`), identical to target package stages. When host and target builds of the same package directory (such as `rust`) run concurrently, their `begin` and `end` lines alias in `time.txt` and cannot be paired or mapped to `host-compile.txt` versus `compile.txt`.

Why it matters here: `scripts/toolchain-build.sh` and `scripts/build.sh` parse `BUILD_TIME_LOG` to attribute build time and verify that board builds run no host toolchain stages (`tests/unit/lib/test_toolchain.py`).

What the patch does: `include/host-build.mk` records host stages as `host-prepare`, `host-configure`, `host-compile` and `host-install`, matching their make targets and log filenames.

Verification log: Unit tests in `tests/unit/lib/test_toolchain.py` and build timing reports distinguish `host-*` stages cleanly from target package stages even when both overlap in parallel builds.

### build: synchronize parallel make output per target in package logs

Patch: `patches/openwrt/0005-build-write-each-job-s-output-whole-to-a-package-s-l.patch`, for openwrt/openwrt.

Problem: Parallel package builds write compiler diagnostics directly to `logs/<package>/compile.txt` from concurrent jobs. Multi-line GCC diagnostics (`In function ...` headers and inlining chains) interleave across jobs, attributing warnings to the wrong function.

Why it matters here: The build's undefined-behavior warning scanner (`docs/undefined-behavior.md`, `tests/unit/test_warnings.py`) attributes every UB-indicative compiler diagnostic to its enclosing function from package compile logs.

What the patch does: `include/package.mk` appends `--output-sync=target` to `PKG_JOBS` when `PKG_BUILD_PARALLEL` is enabled, buffering each job's output until the job finishes while keeping parallel execution under the jobserver.

Verification log: Sub-makes—including LTO `make` invocations running under the build jobserver—inherit `-Otarget`, and `tests/quality/test_undefined_behavior.py` attributes warnings deterministically across both boards.

### build: forward sanitizer flags from TARGET_CFLAGS to TARGET_LDFLAGS

Patch: `patches/openwrt/0006-build-link-with-the-sanitizers-packages-compile-with.patch`, for openwrt/openwrt.

Problem: Sanitizer options control linking as well as compilation: `-fsanitize-trap` suppresses linking a sanitizer runtime, and under LTO GCC expands sanitizer checks at link time using the link command's flags. Packages that link with `TARGET_LDFLAGS` alone (such as Meson packages and built-in Make link rules) drop `-fsanitize-trap=undefined` and emit undefined references to `__ubsan_handle_*` on musl toolchains without `libubsan`.

Why it matters here: The `ubsan` build profile compiles all packages with `-fsanitize=undefined -fsanitize-trap=undefined` under LTO (`quality/undefined-behavior`).

What the patch does: `include/package.mk` appends `$(filter -fsanitize%,$(TARGET_CFLAGS))` to `TARGET_LDFLAGS`. Non-sanitized builds are unchanged.

Verification log: LTO packages such as `mtd` and `glib2` link cleanly in the `ubsan` profile with trap instructions and zero references to `libubsan` symbols.

### build: regenerate outdated bundled libtool scripts in sanitizing builds

Patch: `patches/openwrt/0007-build-sanitizing-builds-use-the-build-s-libtool.patch`, for openwrt/openwrt.

Problem: Bundled `ltmain.sh` scripts shipped inside autotools tarballs pass `-fsanitize=*` to the link command but strip companion flags such as `-fsanitize-trap=*`. Under LTO, libraries linked by those bundled `libtool` scripts emit calls into `libubsan` and fail to link on musl toolchains.

Why it matters here: Every library in the `ubsan` profile must link with trapping checks rather than missing `libubsan` calls (`docs/undefined-behavior.md`).

What the patch does: When `TARGET_CFLAGS` contains `-fsanitize%`, `include/autotools.mk` depends on host `libtool`, runs `autoreconf_target` before `Configure` for packages whose `configure.ac`/`configure.in` uses libtool and whose `ltmain.sh` lacks `-fsanitize*|`, and fails after `Configure` if any freshly generated `libtool` script still strips `-fsanitize*`.

Verification log: In full `ubsan` builds, autotools libraries (`libffi`, `libmd`, `libmnl`, `musl-fts`) regenerate with OpenWrt's patched `libtool` and link with zero `libubsan` references, while packages that do not use libtool (`e2fsprogs`) or have unused subproject `ltmain.sh` copies (`db`'s excluded SQL frontends) are unaffected.

### build: add CONFIG_USE_NO_SEMANTIC_INTERPOSITION for package shared libraries

Patch: `patches/openwrt/0008-build-optionally-bind-calls-within-shared-libraries.patch`, for openwrt/openwrt.

Problem: Compiling shared libraries with `-fPIC` forces intra-library calls to exported functions through the PLT and blocks LTO inlining so `LD_PRELOAD` can interpose internal calls. Interpreter and utility libraries such as `libucode` pay indirect call overhead on every internal API call.

Why it matters here: Orbyt enables `-fno-semantic-interposition` across target packages while keeping toolchain libraries (`libc`) interposable (`config/toolchain.seed`, `docs/optimization.md`).

What the patch does: `Config-build.in` adds `CONFIG_USE_NO_SEMANTIC_INTERPOSITION` (off by default), and `include/package.mk` adds `-fno-semantic-interposition` to `TARGET_CFLAGS` and `TARGET_CXXFLAGS`, registers `semantic-interposition` / `no-semantic-interposition` in `PKG_BUILD_FLAGS` for per-package opt-out, and appends `CONFIG_USE_NO_SEMANTIC_INTERPOSITION` to `TARGET_FLAGS_DEPENDS`.

Verification log: `tests/firmware/test_toolchain.py` verifies `-fno-semantic-interposition` in target package compile flags and confirms toolchain libraries remain built without it.

### build: add TARGET_DISABLED_SERVICES to ship selected init scripts disabled

Patch: `patches/openwrt/0009-build-add-TARGET_DISABLED_SERVICES-to-disable-servic.patch`, for openwrt/openwrt.

Problem: `prepare_rootfs` accepts a third argument listing init scripts to leave disabled in `/etc/rc.d`, which ImageBuilder populates from `DISABLED_SERVICES`, but source builds pass nothing. Packages whose services require site configuration before first start are enabled unconditionally in source-built root filesystems.

Why it matters here: `config/datapath.seed` ships unconfigured optional services disabled until `config-push` or an administrator configures and enables them.

What the patch does: `Config-images.in` adds `CONFIG_TARGET_DISABLED_SERVICES`, and `include/image.mk` and `package/Makefile` pass its space-separated list to every `prepare_rootfs` invocation.

Verification log: Services listed in `CONFIG_TARGET_DISABLED_SERVICES` have no `/etc/rc.d/S*` symlinks on first boot while remaining startable and enableable after configuration.

### rust: pass C sanitizer flags to target Rust link invocations

Patch: `patches/openwrt/0010-rust-link-target-artifacts-with-their-C-s-sanitizers.patch`, for openwrt/openwrt.

Problem: Rust crates that compile C dependencies via `cc-rs` (such as `libsqlite3-sys` or `aws-lc-sys`) compile C objects with `TARGET_CFLAGS`, but `rustc` invokes the target linker using `CARGO_RUSTFLAGS` without `TARGET_LDFLAGS`. Under LTO with `-fsanitize=undefined -fsanitize-trap=undefined`, the link step misses `-fsanitize-trap=undefined` and fails with undefined `__ubsan_handle_*` symbols.

Why it matters here: Rust packages linking C code must build cleanly in the `ubsan` profile (`docs/undefined-behavior.md`).

What the patch does: `include/rust-values.mk` forwards `-fsanitize%` flags from `TARGET_LDFLAGS` into `RUSTC_TARGET_LINK_ARGS` via `-Clink-arg=`, alongside the existing `-z%` linker flags.

Verification log: Rust packages with C build scripts link cleanly under LTO in the `ubsan` profile with trapping sanitizer checks and zero undefined runtime symbols.

### rust: derive target Rust optimization level and CPU from C flags

Patch: `patches/openwrt/0011-rust-compile-target-crates-at-the-C-s-level-and-CPU.patch`, for openwrt/openwrt.

Problem: `include/rust-values.mk` hardcodes `CARGO_PROFILE_RELEASE_OPT_LEVEL=z`, `optimize_for_size`, `-Zlocation-detail=none`, `-Zfmt-debug=shallow` and baseline target CPUs regardless of `TARGET_OPTIMIZATION` and `CONFIG_EXTRA_OPTIMIZATION`. Builds configured with `-O3` and board-specific `-mcpu=` flags still get size-optimized baseline Rust binaries.

Why it matters here: Orbyt compiles firmware for Cortex-A72/A53 (R4S) and Cortex-A76/A55 (R6S) at `-O3` with hardware crypto features (`config/toolchain.seed`, `docs/optimization.md`).

What the patch does: `include/rust-values.mk` derives `RUSTC_TARGET_OPT_LEVEL` from the last `-O*` flag in `TARGET_OPTIMIZATION` and `CONFIG_EXTRA_OPTIMIZATION` (`0..3`, `3` for `-Ofast`, `1` for `-O`/`-Og`, `z` for `-Os`/`-Oz`), restricts size-stripping unstable flags to `z` builds, and on `aarch64` maps GCC's `-mcpu=` (selecting the LITTLE core of big.LITTLE pairs and translating `+crypto` to `+aes` and `+sha2`) into `-Ctarget-cpu=` and `-Ctarget-feature=`. Default `-Os` builds remain unchanged.

Verification log: `tests/firmware/test_toolchain.py` verifies that target Rust crates and `libstd-rust` compile at `opt-level=3` with the board's LITTLE core and `+aes`/`+sha2` features.

### rust: add CONFIG_RUST_PANIC_UNWIND to preserve stack unwinding

Patch: `patches/openwrt/0012-rust-add-an-option-to-unwind-on-panic.patch`, for openwrt/openwrt.

Problem: Unless `CONFIG_DEBUG` is enabled, `include/rust-values.mk` forces `-Cpanic=abort -Cforce-unwind-tables=no` and `CARGO_PROFILE_RELEASE_PANIC=abort` on `libstd-rust` and all target Rust packages. Daemons that isolate per-connection failures with `catch_unwind` or task boundaries abort the entire process on any panic.

Why it matters here: `config/toolchain.seed` enables unwinding panics so network daemons such as `honk` isolate connection-edge panics without dropping all active sessions.

What the patch does: `toolchain/Config.in` adds `CONFIG_RUST_PANIC_UNWIND` (defaulting to `y` if `DEBUG`, depending on `!RUST_PANIC_IMMEDIATE_ABORT`), and `include/rust-values.mk` gates `-Cpanic=abort -Cforce-unwind-tables=no` and `CARGO_PROFILE_RELEASE_PANIC` on `CONFIG_RUST_PANIC_UNWIND` while recording the symbol in `RUST_LIBSTD_CONFIG`.

Verification log: Target Rust packages and `libstd-rust` build with `panic=unwind` and unwind tables when `CONFIG_RUST_PANIC_UNWIND=y`, and keep `panic=abort` when unset.

### tools: libtool: forward all -fsanitize* options to link commands

Patch: `patches/openwrt/0013-tools-libtool-pass-every-sanitizer-option-to-the-lin.patch` (adds `tools/libtool/patches/150-pass-every-sanitizer-option-through-to-the-link.patch`), for GNU libtool, carried by openwrt/openwrt until upstreamed.

Problem: GNU `libtool`'s `func_mode_link` matches `-fsanitize=*` and `-fno-sanitize*` when filtering compiler driver flags for linking, dropping `-fsanitize-trap=*` and `-fsanitize-recover=*`. Libraries linked via `libtool` under `-fsanitize=undefined -fsanitize-trap=undefined` lose `-fsanitize-trap` at link time and fail looking for `libubsan`.

Why it matters here: OpenWrt's host `libtool` regenerates autotools packages during `ubsan` builds (`docs/undefined-behavior.md`).

What the patch does: `build-aux/ltmain.in` widens `-fsanitize=*` to `-fsanitize*` in `func_mode_link`, matching the existing `-fno-sanitize*` wildcard.

Verification log: Autotools packages regenerated with host `libtool` preserve `-fsanitize-trap=undefined` on their link lines and emit trapping checks with no `libubsan` dependency.

### toolchain: track toolchain and kernel-header inputs across all targets

Patch: `patches/openwrt/0014-toolchain-rebuild-it-and-its-targets-when-its-inputs.patch`, for openwrt/openwrt.

Problem: Toolchain component stamps do not hash `toolchain/` contents, so modifying a toolchain patch outside `CONFIG_BUILDBOT` leaves stale toolchain binaries in place. Even in `CONFIG_BUILDBOT`, `.ver_check` ignores `target/linux/generic` files used to build `kernel-headers` and cleans only the currently active `BUILD_DIR`, leaving sibling board target directories compiled against the old toolchain.

Why it matters here: Multiple boards share one source tree and board-neutral toolchain (`docs/dev-setup.md`, `build/boards`), and any change to `toolchain/` or generic kernel headers must invalidate both the toolchain and every board's target build directory safely under parallel `make`.

What the patch does: `toolchain/Makefile` hashes both `toolchain/` and the selected kernel version's `target/linux/generic` files into `.ver_check` in all build modes under `flock`, rebuilding the toolchain when its inputs change and recording `$(TOOLCHAIN_DIR_NAME) $$record` in each target's `$(BUILD_DIR)/.toolchain` so stale per-board `BUILD_DIR`/`STAGING_DIR` trees are cleaned automatically. The obsolete `check-toolchain-clean.sh` script is removed.

Verification log: `tests/build/boards/test_toolchain_check.py` verifies `CONFIG_BUILDBOT` compatibility, per-board target invalidation across multiple boards, and race-free concurrent `.ver_check` execution under parallel `make`.

### toolchain: gcc: synchronize parallel LTRANS make output

Patch: `patches/openwrt/0015-toolchain-gcc-write-each-LTRANS-job-s-output-whole.patch` (adds `toolchain/gcc/patches-15.x/990-lto-wrapper-write-each-LTRANS-job-s-output-whole.patch`), for GCC, carried by openwrt/openwrt until upstreamed.

Problem: When `lto-wrapper` spawns `make` for parallel LTRANS partitions without an outer jobserver (`-flto=auto` on non-jobserver package builds), concurrent LTRANS compiler processes write interleaved multi-line diagnostics to stderr.

Why it matters here: Interleaved LTO link diagnostics corrupt per-function warning attribution in `docs/undefined-behavior.md`.

What the patch does: `gcc/lto-wrapper.cc` passes `--output-sync=target` to the `make` invocation driving parallel LTRANS compilation.

Verification log: `tests/quality/test_undefined_behavior.py` verifies deterministic per-function warning attribution across all LTO links on both boards.

### toolchain: gcc: do not infer zero flexible-array size when LTO hides DECL_INITIAL

Patch: `patches/openwrt/0016-toolchain-gcc-flexible-array-size-needs-the-initiali.patch` (adds `toolchain/gcc/patches-15.x/991-tree-no-flexible-array-size-without-its-object-s-initializer.patch`), for GCC, carried by openwrt/openwrt until upstreamed.

Problem: `component_ref_size()` in `gcc/tree.cc` returns `NULL_TREE` (unknown size) for flexible array members on `DECL_EXTERNAL` objects, but in LTO partitions other than the defining partition `DECL_INITIAL` is replaced by `error_mark_node` while `DECL_EXTERNAL` remains false. GCC then treats the flexible array member as zero-sized, and `-fsanitize=object-size` compiles every access into an unconditional trap.

Why it matters here: Without this fix, `nftables`'s `ct_print()` compiles into a trap instruction under `-flto -fsanitize=undefined -fsanitize-trap=undefined`, breaking `nft` ruleset inspection (`docs/undefined-behavior.md`).

What the patch does: `component_ref_size()` treats `DECL_INITIAL (base) == error_mark_node` like `DECL_EXTERNAL (base)` for flexible array members, returning `NULL_TREE` when the initializer is unavailable in the current LTO partition.

Verification log: `nft list ruleset` and `ct_print()` execute without spurious traps across the `ubsan` test suite.

### toolchain: fortify-headers: update to 3.0.3

Patch: `patches/openwrt/0017-toolchain-fortify-headers-update-to-3.0.3.patch`, for openwrt/openwrt.

Problem: OpenWrt ships `fortify-headers` 1.1, which evaluates `__builtin_object_size` only and therefore treats `_FORTIFY_SOURCE=3` identically to level 1, leaving dynamically sized allocations unchecked.

Why it matters here: `config/toolchain.seed` builds target packages with `-D_FORTIFY_SOURCE=3` (`firmware/toolchain`), requiring `__builtin_dynamic_object_size` support from `fortify-headers` 3.

What the patch does: `toolchain/fortify-headers/Makefile` updates to 3.0.3 (`580e027ed527`), drops two patches merged upstream (`001-__ppoll_time64.patch` and `002-strings.h-add-__extension__-mark.patch`), and refreshes `003-stdio.h-ignore-Wformat-nonliteral-in-snprintf-and-sp.patch` for GCC `__builtin_va_arg_pack()`.

Verification log: `tests/firmware/test_toolchain.py` verifies `fortify-headers` >= 3 and `_FORTIFY_SOURCE=3` across the target package build.

### toolchain: fortify-headers: trap sprintf and vsprintf into a zero-room buffer

Patch: `patches/openwrt/0018-toolchain-fortify-headers-trap-a-sprintf-to-a-full-b.patch` (adds `toolchain/fortify-headers/patches/100-stdio-trap-a-sprintf-to-a-full-buffer.patch`), for jvoisin/fortify-headers, carried by openwrt/openwrt until upstreamed.

Problem: `fortify-headers` 3.0.3 bounds `sprintf` and `vsprintf` using `__bos(__s, 2)` (minimum remaining object size) and falls back to the unchecked libc call when `__bos(__s, 2) == 0`. Because `__bos(__s, 2)` returns `0` both for unknown buffers and for known buffers with zero bytes remaining (`buf + sizeof(buf)`), writing past the end of a known full buffer bypasses fortification and triggers `-Werror=array-bounds` in callers such as `mbedtls`.

Why it matters here: All packages compile at `_FORTIFY_SOURCE=3`, where both `mbedtls` builds (`-Werror`) and runtime buffer-end overflow traps must hold.

What the patch does: When `__bos(__s, 2)` is `0`, `include/stdio.h` checks `__bos(__s, 0) == 0` (maximum remaining size is also zero, distinguishing a known full buffer from an unknown `(size_t)-1` object) and emits `__builtin_trap()`, with unit tests `test_sprintf_full` and `test_vsprintf_full`.

Verification log: The `fortify-headers` test suite (`test_sprintf_full`, `test_vsprintf_full`) traps as expected and `mbedtls` compiles cleanly at `_FORTIFY_SOURCE=3` with `-Werror`.

### kernel: netfilter: ctnetlink: avoid losing counters in zeroing dumps

Patch: `patches/openwrt/0019-kernel-lose-no-conntrack-counts-in-a-zeroing-dump.patch` (adds `target/linux/generic/pending-6.18/709-netfilter-ctnetlink-lose-no-counters-in-a-zeroing-dump.patch`), for netfilter's nf.git, carried by openwrt/openwrt until upstreamed.

Problem: `IPCTNL_MSG_CT_GET_CTRZERO` dumps connection entries while atomically zeroing their byte and packet counters. `ctnetlink_dump_acct()` zeroes each direction's counters before verifying that both counter attributes and trailing extension attributes fit in the netlink `sk_buff`. When an entry overflows the `sk_buff` tailroom, netlink rolls back the partial message and retries the entry in the next `sk_buff`, where its already-zeroed counters now read as `0`.

Why it matters here: `nlbwmon` polls conntrack accounting via zeroing dumps (`services/traffic-accounting`); dropped boundary counters silently lose traffic for active flows whenever the conntrack table spans multiple netlink buffers.

What the patch does: `ctnetlink_dump_acct()` checks `skb_tailroom(skb) < ctnetlink_acct_size(ct)` before zeroing when `type == IPCTNL_MSG_CT_GET_CTRZERO`, and `ctnetlink_dump_extinfo()` invokes `ctnetlink_dump_acct()` last so no subsequent attribute failure can roll back an already-zeroed entry.

Verification log: `tests/services/traffic_accounting/test_counts.py` (`Many connections at once`) verifies zero lost bytes across hundreds of concurrent connections spanning multiple netlink dump buffers on both boards.

### uboot-rockchip: make fragment Kconfig merges non-interactive

Patch: `patches/openwrt/0021-uboot-rockchip-configure-without-asking.patch` (adds `120-kconfig-run-olddefconfig-after-merging-fragments.patch` and `121-kconfig-default-to-zero-if-int-hex-symbol-lacks-default.patch`), for U-Boot, carried by openwrt/openwrt until upstreamed.

Problem: U-Boot's Kconfig defaults `int` and `hex` symbols without an explicit `default` property to `""`, which Kconfig rejects as invalid, and `scripts/kconfig/Makefile` merges `.config` fragments by piping `yes ""` into `make oldconfig`. Enabling an option such as `CONFIG_ENV_REDUNDANT=y` on a defconfig that exposes an unset `hex` symbol (`ENV_ADDR_REDUND`) causes `make oldconfig` to prompt infinitely in an unbounded log loop.

Why it matters here: `uboot/orbyt-ab.config` merges redundant U-Boot environment fragments across Rockchip board defconfigs during non-interactive builds.

What the patches do: Backport two Linux Kconfig commits to U-Boot: `120` switches fragment merging from `yes "" | make oldconfig` to `make olddefconfig` (Linux `3266c806dc86`), and `121` defaults `S_INT` to `"0"` and `S_HEX` to `"0x0"` when no default is specified (Linux `6262afa10ef7`, adapted for U-Boot's `symbol_empty` initialization).

Verification log: Merging `uboot/orbyt-ab.config` onto Rockchip board defconfigs completes non-interactively with zero Kconfig prompts.

### rockchip: wait for a NIC's IRQ only during that NIC's hotplug event

Patch: `patches/openwrt/0022-rockchip-wait-for-a-NIC-s-IRQ-only-on-that-NIC-s-own.patch`, for openwrt/openwrt.

Problem: `40-net-smp-affinity` runs on every `net` `add` hotplug event and sleeps up to 10 seconds per configured NIC waiting for its IRQ name to appear in `/proc/interrupts`. Because `procd` serializes hotplug scripts, creating virtual interfaces (bridges, veths, tunnels) stalls behind every NIC whose driver uses a different IRQ name (such as virtio NICs) or has not opened yet.

Why it matters here: Proxy veth pairs and container bridges must bind promptly without minute-long hotplug stalls (`network/transparent-proxy`).

What the patch does: `set_interface_core` waits for `get_device_irq` only when `INTERFACE` matches the target NIC; on any other device's `add` event it applies affinity immediately if the NIC's IRQ is already present in `/proc/interrupts` and returns otherwise.

Verification log: Virtual device hotplug events complete without 10-second stalls when virtio or unopened NICs lack matching `/proc/interrupts` lines, while physical NICs opening later still receive affinity on subsequent events.

### base-files: fwtool: read firmware verification keys from /etc/usign/keys

Patch: `patches/openwrt/0024-base-files-fwtool-read-firmware-keys-from-etc-usign-.patch`, for openwrt/openwrt.

Problem: `fwtool_check_signature()` passes `-P /etc/opkg/keys` to `ucert`, tying `usign` firmware image verification to legacy `opkg` directory paths on `apk`-based images.

Why it matters here: Orbyt ships `apk` with zero `/etc/opkg` paths (`forbidden-patterns`), and `orbyt-keyring` installs firmware trust anchors in `/etc/usign/keys` (`release/signing`).

What the patch does: `fwtool_check_signature()` uses `/etc/usign/keys` when that directory exists and falls back to `/etc/opkg/keys` otherwise.

Verification log: System upgrade signature tests (`firmware/ab-upgrade`) accept images signed by `/etc/usign/keys` and reject unsigned or untrusted images on both boards.

### procd: resolve the init script name inside _procd_add_mount_trigger

Patch: `patches/openwrt/0026-procd-name-the-script-a-mount-trigger-runs-from-init.patch`, for openwrt/openwrt.

Problem: `_procd_add_mount_trigger` emits `/etc/init.d/$name` relying on an unpassed caller variable `name`. Calling it directly or from a helper function that uses `local name` for another purpose registers the wrong script path in the trigger command.

Why it matters here: Init scripts with `local name` variables (such as share or instance iterators) register mount and unmount triggers through `procd.sh`.

What the patch does: `_procd_add_mount_trigger` resolves `local script=$(readlink "$initscript")` and `$(basename ${script:-$initscript})` itself instead of reading `$name` from its caller's scope.

Verification log: Mount triggers registered from functions defining `local name` invoke `/etc/init.d/<service>` reliably.

### procd: split multiple mount points into an or condition in mount triggers

Patch: `patches/openwrt/0027-procd-one-condition-for-the-mount-points-of-a-mount-.patch`, for openwrt/openwrt.

Problem: `_procd_add_action_mount_trigger` passes `"$mountpoints"`—the newline-separated output of `procd_get_mountpoints`—as a single quoted argument to `_procd_add_mount_trigger`. When paths span two or more mount points, `_procd_add_mount_trigger` emits one `["eq", "target", "/mnt/a\n/mnt/b"]` predicate that no mount event can ever match.

Why it matters here: Services watching multiple shares or nested fstab mount points (`services/file-sharing`) must reload when any enclosing mount point changes.

What the patch does: `_procd_add_action_mount_trigger` splits `$mountpoints` on newlines with `set -f` into positional arguments so `_procd_add_mount_trigger` constructs an `or` expression matching each mount point individually.

Verification log: Services watching paths across multiple or nested mount points trigger on each individual mount event (`tests/services/file_sharing/test_shares.py`).

### procd: handle spaces and /proc/mounts escapes in procd_mountpoints_ready

Patch: `patches/openwrt/0028-procd-a-mount-point-with-a-space-in-it-counts-as-mou.patch`, for openwrt/openwrt.

Problem: `procd_mountpoints_ready` iterates `for mountpoint in $(procd_get_mountpoints "$@")`, splitting mount paths on spaces, and compares `$mountpoint` directly against field `$2` of `/proc/mounts` via `awk -v target=...` without decoding kernel octal escapes (`\040`, `\011`, `\012`, `\134`). Any mount point containing whitespace always reports as unmounted.

Why it matters here: Services gated on `procd_mountpoints_ready` must handle arbitrary valid fstab mount paths accurately.

What the patch does: `procd_mountpoints_ready` splits `procd_get_mountpoints` output on newlines alone, passes `MOUNTPOINT` through `ENVIRON` (avoiding `awk -v` backslash interpretation), and unescapes `/proc/mounts` octal sequences before comparison.

Verification log: `procd_mountpoints_ready` accurately detects mounted and unmounted paths containing spaces or backslashes.

### procd: add unmount triggers alongside mount triggers in procd.sh

Patch: `patches/openwrt/0029-procd-trigger-init-scripts-on-unmounts-too.patch`, for openwrt/openwrt.

Problem: `procd.sh` provides helpers to reload or restart an init script on `mount.add`, but none for `mount.remove`. Services whose storage disappears keep running against detached descriptors or underlying rootfs directories.

Why it matters here: File sharing (`ksmbd`), persistent logging (`ubox`) and container services must withdraw or stop cleanly when `/mnt/data` is unmounted (`storage/data-disk`, `services/file-sharing`).

What the patch does: `procd.sh` generalizes `_procd_add_action_mount_trigger` into `_procd_add_mount_event_trigger` and exports `procd_add_action_unmount_trigger`, `procd_add_reload_unmount_trigger` and `procd_add_restart_unmount_trigger` bound to `mount.remove`.

Verification log: Unmounting the data disk fires `mount.remove` triggers and stops or reconfigures dependent services on both boards (`tests/services/file_sharing/test_shares.py`, `tests/storage/data_disk/test_disk.py`).

### procd: add procd_set_triggers to register triggers before probing state

Patch: `patches/openwrt/0030-procd-let-a-service-set-its-triggers-before-its-inst.patch`, for openwrt/openwrt.

Problem: `procd.sh` transmits a service's `triggers` array only inside `_procd_close_service` after `start_service` returns. If `start_service` checks `procd_mountpoints_ready` and skips an unmounted path, a disk that finishes mounting before `_procd_close_service` registers the triggers emits `mount.add` while no trigger is active, leaving the service permanently idle.

Why it matters here: Boot-time races between USB storage hotplug and `ubox`/`ksmbd` startup can otherwise leave logging or file shares inactive.

What the patch does: `procd.sh` adds `procd_set_triggers`, which registers `service_triggers` in an isolated subshell via `service set` before `start_service` inspects mount state or opens instances.

Verification log: Mounting a filesystem immediately after `procd_mountpoints_ready` returns false during `start_service` queues the mount trigger and starts the service once `start_service` releases its lock.

### procd: run firmware image validation asynchronously in uloop

Patch: `patches/openwrt/0031-procd-validate-firmware-images-without-blocking.patch` (adds `package/system/procd/patches/100-system-validate-images-without-blocking-the-main-loop.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `validate_firmware_image` and `sysupgrade` ubus handlers execute `/usr/libexec/validate_firmware_image` and read its stdout synchronously until EOF. While validation decompresses and hashes a full firmware archive, PID 1 stalls its main `uloop`, answering no ubus requests, supervising no services and feeding no hardware watchdog.

Why it matters here: Validating large firmware images on loaded or emulated hardware can exceed the watchdog timeout and reset the router mid-validation (`firmware/ab-upgrade`).

What the patch does: `system.c` streams `/usr/libexec/validate_firmware_image` output asynchronously over a non-blocking `O_CLOEXEC` pipe registered with `uloop_fd`, isolates JSON parsing state per request, and completes the request via `ubus_defer_request` once validation finishes.

Verification log: `procd` continues answering `ubus` requests and feeding the watchdog throughout firmware image validation and A/B upgrades on both boards.

### procd: expose pending and running trigger commands over ubus

Patch: `patches/openwrt/0032-procd-report-the-trigger-commands-yet-to-run.patch` (adds `package/system/procd/patches/101-service-report-the-trigger-commands-yet-to-run.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `reload_config` and `ubus call service event` return as soon as matching trigger commands are queued, while `procd` executes them serially after per-trigger delays (`PROCD_RELOAD_DELAY`). Callers have no way to observe when queued reloads have finished running.

Why it matters here: `config-push` and system tests must wait until `procd` finishes executing every reload queued by a UCI commit before verifying service health (`ops/config-push`).

What the patch does: `service/service.c` and `service/trigger.c` add a `trigger_commands` method on the `service` ubus object returning all `delayed` (with remaining ms), `queued` and `running` (with PID) trigger commands.

Verification log: `config-push` and test harness polling wait on `ubus call service trigger_commands` to reach an empty `commands` array with zero premature health-check races.

### procd: preserve service and instance cgroups across restarts and respawns

Patch: `patches/openwrt/0033-procd-keep-the-cgroup-of-an-instance-that-runs-again.patch` (adds `package/system/procd/patches/102-instance-keep-the-cgroup-of-an-instance-that-runs-again.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `instance_exit_done` calls `instance_rmdir_cgroup` immediately upon process exit before checking whether the instance is restarting or respawning. Removing and recreating `/sys/fs/cgroup/services/<service>` wipes cgroup attributes configured by the init script, such as `cpuset.cpus` CPU pinning.

Why it matters here: `honk` pins its proxy workers to big cores via `/sys/fs/cgroup/services/honk/cpuset.cpus`; a restart or respawn otherwise resets CPU affinity to all cores.

What the patch does: `service/instance.c` stops removing the cgroup in `instance_exit_done`, leaving cgroup removal to `instance_free` when the instance is actually deleted.

Verification log: Service cgroup settings including `cpuset.cpus` persist across `restart` and `respawn` cycles.

### procd: cancel hung boot scripts when shutdown begins

Patch: `patches/openwrt/0034-procd-cancel-running-boot-scripts-when-shutdown-star.patch` (adds `package/system/procd/patches/103-rcS-cancel-the-boot-scripts-still-running-when-the-shutdown-starts.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `rcS()` reinitializes its single-slot `runqueue` with `runqueue_init(&q)`, which clears queued tasks without resetting `running_tasks`. If a boot `S*` script hangs and a reboot or trial-deadline rollback triggers shutdown, `running_tasks` stays at the `max_running_tasks = 1` limit, no `K*` shutdown script ever starts and the reboot hangs forever.

Why it matters here: `orbyt-trial` triggers an automatic rollback reboot if boot health checks do not complete before the trial deadline (`firmware/boot-rollback`); a hung boot script must never block that reboot.

What the patch does: `rcS.c` initializes `q` once in `rc_init()`, calls `runqueue_cancel(&q)` when a new `rcS` pass starts (dropping unstarted boot scripts and sending `SIGTERM` followed 10 s later by `SIGKILL` to any running boot script), and guards `q_initd_complete` when `fd < 0`.

Verification log: Triggering `reboot` while an init or `uci-defaults` script is stuck in an infinite loop terminates the hung script after the cancel timeout and completes shutdown and rollback (`firmware/boot-rollback`).

### procd: forward ubus.object.add registrations to service triggers

Patch: `patches/openwrt/0035-procd-let-a-service-act-when-a-ubus-object-appears.patch` (adds `package/system/procd/patches/104-service-pass-object-registrations-to-the-triggers.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `watch_subscribe_cb` in `service/watch.c` consumes `ubus.object.add` notifications only for `watch` subscriptions and never forwards them to `trigger_event`. Services whose daemons accept configuration over `ubus` after startup had to poll with `ubus wait_for` or misuse `service_running`.

Why it matters here: `qosify` configures its daemon over `ubus` whenever `qosify` registers on the bus at boot, manual start or respawn (`network/qos`).

What the patch does: `service/watch.c` passes `ubus.object.add` events to `trigger_event`, and `procd.sh` exports `procd_add_object_trigger` and `procd_add_reload_object_trigger`.

Verification log: Daemons registering a watched `ubus` object fire `procd_add_reload_object_trigger` on initial start and after every `procd` respawn without polling or status-hook side effects (`tests/network/test_qos.py`).

### procd: mark halting instances as stopping so procd_running excludes them

Patch: `patches/openwrt/0036-procd-an-instance-procd-stops-is-not-running.patch` (adds `package/system/procd/patches/105-instance-report-an-instance-stopped-for-good.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `instance_dump` reports `"running": true` for as long as the child PID has not exited, even after `procd` has sent `SIGTERM` to stop the instance permanently (`in->halt && !in->restart`). `procd_running` then treats a stopping service as active, causing conditional reload hooks to restart a service that was just stopped.

Why it matters here: Init scripts and triggers that act only on active services must not resurrect an instance during its `SIGTERM` grace window.

What the patch does: `service/instance.c` emits `"stopping": true` in `instance_dump` when `in->proc.pending && in->halt && !in->restart`, and `procd_running` in `procd.sh` excludes instances with `stopping` set.

Verification log: `procd_running` returns false immediately after `stop` is issued while the process is still draining during its termination timeout.

### procd: add keep_descendants instance parameter for session servers

Patch: `patches/openwrt/0037-procd-let-an-instance-keep-its-descendants.patch` (adds `package/system/procd/patches/106-instance-let-an-instance-keep-its-descendants.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `procd` kills every process remaining in a non-jailed instance's cgroup whenever the main listener process exits, including during configuration restarts. For `dropbear`, active SSH sessions live as child processes in the listener's cgroup, so restarting `dropbear` severs every connected SSH session—including `config-push` or an interactive administrator.

Why it matters here: `config-push` and administrative SSH changes to `dropbear` must reload the listener without killing active SSH sessions (`ops/config-push`).

What the patch does: `service/instance.c` and `procd.sh` add a boolean `keep_descendants` instance attribute (analogous to systemd's `KillMode=process` for non-jailed instances) that skips `instance_kill_cgroup` / `instance_remove_cgroup` when the listener exits or restarts.

Verification log: Restarting a service with `keep_descendants` set replaces the listener PID while leaving child session processes running undisturbed.

### procd: retry EINTR when ujail reads its child handshake byte

Patch: `patches/openwrt/0038-procd-a-signal-during-a-jail-s-set-up-does-not-stall.patch` (adds `package/system/procd/patches/107-jail-read-the-child-s-first-word-through-a-signal.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `post_main` in `jail/jail.c` waits for the jailed child's synchronization byte using a raw `read(pipes[0], sig_buf, 1)`. If a signal such as `SIGHUP` from a concurrent service reload arrives during jail setup, `read()` returns `-1` (`EINTR`), and `ujail` enters a blocking `waitpid()` while the child blocks waiting for `ujail`'s reply—deadlocking forever while `procd` reports the instance as running.

Why it matters here: `dnsmasq` runs under `ujail` and receives multiple reloads as network interfaces come up at boot (`firmware/base-system`, `network/dns`).

What the patch does: `jail/jail.c` replaces the raw `read()` with `xread_byte()`, which retries on `EINTR` like the surrounding jail handshake reads.

Verification log: `tests/firmware/test_base_system.py` verifies that jailed services signalled during startup complete jail initialization without deadlocking on both boards.

### procd: emit service.data.update triggers even when an instance restarts

Patch: `patches/openwrt/0039-procd-announce-data-that-a-restarted-instance-drops.patch` (adds `package/system/procd/patches/108-instance-announce-data-that-a-restarted-instance-drops.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `instance_update()` in `service/instance.c` fires `service_data_trigger` for changed `data` blobs (such as per-instance `firewall` rules) only on the `else if` branch where the process does not restart. When an instance restarts or starts from a stopping state with modified or removed `data`, `firewall4` is never notified and stale firewall rules remain loaded.

Why it matters here: Reconfiguring `einat` (for example disabling `inbound_mark`) restarts the instance while dropping its firewall rule data (`network/nat`).

What the patch does: `instance_update()` checks `!blobmsg_list_equal(&in->data, &in_new->data)` unconditionally before the restart/start branches and triggers `service_data_trigger` on both old and new data lists.

Verification log: `tests/network/test_nat.py` verifies that restarting `einat` without `inbound_mark` immediately triggers a firewall reload that removes the stale rule.

### procd: compare full attribute payloads in blobmsg_list_equal

Patch: `patches/openwrt/0040-procd-see-a-change-at-the-end-of-a-value.patch` (adds `package/system/procd/patches/109-utils-compare-the-whole-of-a-list-s-attributes.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `blobmsg_list_equal()` in `utils/utils.c` calls `memcmp(n1->data, n2->data, blob_len(n1->data))`. Because `blob_len()` returns payload length excluding the 4-byte `struct blob_attr` header while `n1->data` points to the header, the final 4 bytes of every attribute payload are never compared. Changes at the end of environment variables, limits, jail mounts or instance data of equal length fail to restart the instance.

Why it matters here: Single-digit port, limit or mount-mode changes at the end of an instance parameter must reliably restart the service (`firmware/base-system`).

What the patch does: `blobmsg_list_equal()` delegates attribute comparison to `blob_attr_equal()`, matching how `command` attributes are compared.

Verification log: `tests/firmware/test_base_system.py` (`A change of a value's last character`) verifies that changing the final character of an environment variable restarts the instance on both boards.

### procd: reset respawn crash count on explicit start or configuration change

Patch: `patches/openwrt/0041-procd-count-no-crashes-from-before-a-start.patch` (adds `package/system/procd/patches/110-instance-count-no-crashes-from-before-a-start.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until upstreamed.

Problem: `instance_update()` preserves `in->respawn_count` when an administrator or init script explicitly starts a stopped/crashed instance or restarts a running instance with a new configuration. An instance that previously hit the crash-loop threshold is immediately abandoned on its very next failure, and frequently reloaded services accumulate unrelated exits across configurations.

Why it matters here: Explicitly starting or reconfiguring a service must give the new invocation its full respawn retry budget (`firmware/base-system`).

What the patch does: `instance_update()` resets `in->respawn_count = 0` whenever `changed || !running || stopping`.

Verification log: `tests/firmware/test_base_system.py` (`A service started again after its crashes`) verifies that restarting a crash-looped service restores its full retry budget on both boards.

### fstools: libblkid-tiny: format UUID bytes without misaligned u16 loads

Patch: `patches/openwrt/0043-fstools-format-a-UUID-without-assuming-its-alignment.patch` (adds `package/system/fstools/patches/100-libblkid-tiny-format-a-UUID-without-assuming-its-alignment.patch`), for git.openwrt.org/project/fstools, carried by openwrt/openwrt until upstreamed.

Problem: `blkid_probe_set_uuid_as()` casts `unsigned char *uuid` to `unsigned short *` and reads 16-bit words. Filesystem superblocks place UUIDs at arbitrary byte offsets (btrfs's device item UUID sits at odd offset `0x10b`), causing misaligned loads and undefined behavior.

Why it matters here: In the `ubsan` profile, `block info` traps on every btrfs data disk (`docs/undefined-behavior.md`, `storage/data-disk`).

What the patch does: `libblkid-tiny.c` formats all 16 UUID bytes directly with `%02x` without casting to `unsigned short *`.

Verification log: `block info` probes btrfs volumes with zero UBSan traps across both boards.

### fstools: blockd: emit mount.remove after unmounting with the device's mount point

Patch: `patches/openwrt/0044-fstools-send-mount.remove-once-the-device-is-unmount.patch` (adds `package/system/fstools/patches/101-blockd-send-mount.remove-once-the-device-is-unmounted.patch`), for git.openwrt.org/project/fstools, carried by openwrt/openwrt until upstreamed.

Problem: On hotplug device removal, `block` notifies `blockd` to drop the device before unmounting it, and `blockd_umount` emits `mount.remove` prior to unmount using a stale static `oldtarget` buffer when the device was already forgotten. Consequently `mount.remove` either carries the wrong mount point (missing `procd` unmount triggers) or fires while the filesystem is still mounted in `/proc/mounts`.

Why it matters here: Services relying on `procd` unmount triggers (`ksmbd`, `ubox`) must see the mount point already gone from `/proc/mounts` when `mount.remove` arrives (`services/file-sharing`, `storage/data-disk`).

What the patch does: `block.c` unmounts the device before telling `blockd` to forget it and notifies a new `umounted` method on `blockd` once `umount` succeeds; `blockd.c` emits `mount.remove` from `blockd_umounted` with the device's actual `target` mount point (and emits no event if `umount` failed).

Verification log: Hot-unplugging or unmounting the data disk fires `mount.remove` with `/mnt/data` after `/proc/mounts` is updated, stopping shares and log writers cleanly (`tests/services/file_sharing/test_shares.py`).

### fstools: libfstools: fall back to ramoverlay when mounting rootfs_data fails

Patch: `patches/openwrt/0045-fstools-use-the-RAM-overlay-when-the-mount-fails.patch` (adds `package/system/fstools/patches/102-libfstools-use-the-RAM-overlay-when-the-mount-fails.patch`), for git.openwrt.org/project/fstools, carried by openwrt/openwrt until upstreamed.

Problem: `mount_overlay()` in `libfstools/overlay.c` falls back to `ramoverlay()` when pivoting into a mounted overlay fails, but returns an error directly when `overlay_mount_fs()` itself fails. A corrupted overlay partition leaves `/` mounted read-only on the base image, causing `uci-defaults` and network initialization to fail and leaving the router unreachable.

Why it matters here: A router whose overlay filesystem is corrupted must still boot into a reachable RAM-backed default state for recovery or trial rollback (`firmware/rootfs`).

What the patch does: `mount_overlay()` logs the mount failure and falls back to `ramoverlay()` whenever `overlay_mount_fs()` fails.

Verification log: Booting with an unmountable overlay partition falls back to `ramoverlay()` and brings up the LAN and SSH cleanly.

### ubox: start and stop file logging strictly with its mount point

Patch: `patches/openwrt/0046-ubox-log-to-a-file-only-while-its-mount-point-is-mou.patch`, for openwrt/openwrt.

Problem: `log.init` checks whether `log_file`'s mount point is mounted only when `_BOOT=1` (and accepts any outer mounted prefix for nested fstab mounts), so a later start or reload while the disk is absent creates directories on the root filesystem underneath the mount point. Furthermore, unmounting the disk leaves `logread -f -F` holding an open descriptor on the detached filesystem, and remounting sees the stale `logfile` instance still running.

Why it matters here: Persistent system logs write to `/mnt/data/logs/messages` on the removable data disk (`storage/data-disk`) and must never leak writes onto the root flash or hang onto unmounted filesystems.

What the patch does: `log.init` calls `procd_set_triggers` before probing state, gates `start_service_file` on `procd_mountpoints_ready "${log_file}"` on every start and reload (dropping `boot()`), and pairs the `mount.add` `start` trigger with a `mount.remove` trigger invoking `stop_file` (`procd_kill log logfile`) so remounts always launch a fresh file reader.

Verification log: `tests/storage/data_disk/test_disk.py` verifies that restarting `log` without the data disk writes nothing to the rootfs, attaching the disk starts file logging, and unmounting/remounting stops and restarts `logread` cleanly on both boards.

### ubox: enable procd respawn on file and remote logread instances

Patch: `patches/openwrt/0047-ubox-respawn-the-log-s-readers.patch`, for openwrt/openwrt.

Problem: `log.init` enables `procd_set_param respawn` on `logd` but omits it on the `logread` instances forwarding logs to a file or remote syslog server. If a `logread` follower exits or crashes, persistent or remote logging stops silently until manual intervention or reboot.

Why it matters here: Persistent file logging on `/mnt/data` and configured remote syslog forwarding must recover automatically if `logread` terminates (`storage/data-disk`).

What the patch does: `start_service_file` and `start_service_remote` in `log.init` both set `procd_set_param respawn`.

Verification log: Killing the `logfile` `logread` process results in `procd` respawning it within seconds and resuming writes to `/mnt/data/logs/messages`.

### ubus: libubus: retry EINTR while reading ubusd's initial hello message

Patch: `patches/openwrt/0048-ubus-read-the-hello-through-a-signal.patch` (adds `package/system/ubus/patches/100-libubus-read-the-hello-through-a-signal.patch`), for git.openwrt.org/project/ubus, carried by openwrt/openwrt until upstreamed.

Problem: `ubus_reconnect()` in `libubus-io.c` reads `ubusd`'s greeting header and payload with blocking `read()` calls before switching the socket to non-blocking mode. If a signal (such as `SIGHUP` from a reload) interrupts either `read()`, `ubus_reconnect()` returns `UBUS_STATUS_CONNECTION_FAILED`, causing callers like `ujail` and `dnsmasq` to exit at startup.

Why it matters here: Rapid interface hotplug reloads during boot deliver `SIGHUP` to `ujail`/`dnsmasq` while connecting to `ubusd` (`firmware/base-system`, `network/dns`).

What the patch does: `libubus-io.c` introduces `read_hello()`, retrying `read()` while `ret < 0 && errno == EINTR` for both the greeting header and attribute payload.

Verification log: `tests/firmware/test_base_system.py` (`A jail signalled while it waits for the bus`) pauses `ubusd` with `SIGSTOP`, sends `SIGHUP` during `ubus` connection setup, resumes `ubusd` and verifies 100% connection survival on both boards.

### uci: keep the old configuration file when a commit cannot be written

Patch: `patches/openwrt/0049-uci-keep-the-old-configuration-when-a-write-fails.patch` (adds `package/system/uci/patches/100-file-keep-the-old-configuration-when-a-write-fails.patch`), for git.openwrt.org/project/uci, carried by openwrt/openwrt until upstreamed.

Problem: `uci_file_commit()` writes the package to a temporary file, never checks `ferror()`, `fflush()` or `fsync()`, and renames the file over the old one. With one or two free blocks left on the overlay, the truncated file replaces a sound one and `uci commit` returns `0`.

Why it matters here: `/etc/config` lives on the F2FS overlay (`firmware/base-system`); a truncated `network` or `firewall` no longer parses, so the next boot comes up without a network or without its rules.

What the patch does: `file.c` renames the temporary file only once `fflush()`, `ferror()` and `fsync()` confirm that all of it was written; otherwise it unlinks the file and returns `UCI_ERR_IO`.

Verification log: On a full `tmpfs`, the unpatched library truncates the file with one free block left and returns `0`; the patched library keeps the old file and returns `1` (`I/O error`) with one or no free block, and commits normally with room. `tests/firmware/test_rootfs.py` repeats it on a full overlay.

### binutils: forward all -fsanitize* options through bundled ltmain.sh

Patch: `patches/openwrt/0050-binutils-pass-every-sanitizer-option-through-its-lib.patch` (adds `package/devel/binutils/patches/100-ltmain-pass-every-sanitizer-option-through-to-the-link.patch`), for GNU binutils, carried by openwrt/openwrt until upstreamed.

Problem: `binutils` cannot run `autoreconf` (using `PKG_FIXUP:=patch-libtool` instead), and its bundled `ltmain.sh` passes `-fsanitize=*` while stripping `-fsanitize-trap=*`, causing `libsframe` to fail linking in `ubsan` builds for lack of `libubsan`.

Why it matters here: `binutils` builds as a target dependency in full `ubsan` profile builds (`docs/undefined-behavior.md`).

What the patch does: `ltmain.sh` widens `-fsanitize=*` to `-fsanitize*` in `func_mode_link`, matching the `tools/libtool` fix.

Verification log: All six `binutils` libraries compile and link in the `ubsan` profile with trapping checks and zero `libubsan` references.

### libubox: blobmsg_json: read 64-bit integers via blobmsg_get_u64

Patch: `patches/openwrt/0051-libubox-blobmsg_json-do-not-assume-aligned-64-bit-in.patch` (adds `package/libs/libubox/patches/100-blobmsg_json-read-64-bit-integers-without-assuming-alignment.patch`), for git.openwrt.org/project/libubox, carried by openwrt/openwrt until upstreamed.

Problem: Blob attributes are 4-byte aligned, so `BLOBMSG_TYPE_INT64` payloads frequently sit on 4-byte rather than 8-byte boundaries, yet `blobmsg_format_element()` dereferences `*(uint64_t *)data` directly—undefined behavior that traps under UBSan.

Why it matters here: `ubus call` and JSON formatters across the base system format 64-bit counters on every boot (`docs/undefined-behavior.md`).

What the patch does: `blobmsg_json.c` reads `BLOBMSG_TYPE_INT64` values with `blobmsg_get_u64(attr)`, which reassembles two aligned 32-bit words just as `blobmsg_get_double(attr)` already does.

Verification log: `ubus call` formats 64-bit attributes with zero UBSan alignment traps on both boards.

### ncurses: tinfo: assemble 32-bit terminfo numbers using unsigned shifts

Patch: `patches/openwrt/0052-ncurses-read-32-bit-numbers-without-a-signed-shift-o.patch` (adds `package/libs/ncurses/patches/100-tinfo-read-32-bit-numbers-without-a-signed-shift-overflow.patch`), for ncurses, carried by openwrt/openwrt until upstreamed.

Problem: `convert_32bits()` in `ncurses/tinfo/read_entry.c` evaluates `ch << (8 * j)` where `unsigned char ch` promotes to signed `int`. When `j == 3` and `ch >= 0x80` (true for absent `-1` / cancelled `-2` capabilities and extended entries such as `xterm-256color`), shifting into the sign bit causes signed overflow undefined behavior.

Why it matters here: Opening a web terminal (`services/web-terminal`) launches `zsh` with `TERM=xterm-256color`, which traps immediately in `ubsan` builds without this fix (`docs/undefined-behavior.md`).

What the patch does: `convert_32bits()` casts `ch` to `unsigned` before shifting (`(unsigned) ch << (8 * j)`) and converts back to the destination integer type.

Verification log: Interactive shells and curses utilities load `xterm-256color` with zero UBSan traps on both boards.

### uclient: set expected peer CN before starting the TLS handshake

Patch: `patches/openwrt/0053-uclient-name-the-peer-before-the-TLS-handshake.patch` (adds `package/libs/uclient/patches/100-uclient-http-name-the-peer-before-the-handshake.patch`), for git.openwrt.org/project/uclient, carried by openwrt/openwrt until upstreamed.

Problem: `uclient_setup_https()` calls `ssl_ops->init_fd()` before `ssl_ops->set_peer_cn()`. Because `init_fd()` immediately drives the first handshake step, a fast local or cached server whose TLS flight is already readable completes certificate verification before `peer_cn` is set, leaving `valid_cn == false` on `libustream-openssl` and failing the HTTPS request (`Failed to send request`).

Why it matters here: `uclient-fetch` is one of the image's onboard HTTPS clients (`firmware/key-exchange`).

What the patch does: `uclient-http.c` calls `uh->ssl_ops->set_peer_cn()` prior to `uh->ssl_ops->init_fd()`, as supported by `ustream-ssl`.

Verification log: HTTPS fetches over `uclient` succeed reliably even when the TLS server's handshake flight arrives before the client's first event-loop poll.

### ustream-ssl: openssl: treat TCP EOF without close_notify as end-of-stream

Patch: `patches/openwrt/0054-ustream-ssl-an-EOF-without-close_notify-ends-the-str.patch` (adds `package/libs/ustream-ssl/patches/100-ustream-openssl-an-EOF-without-close_notify-ends-the-stream.patch`), for git.openwrt.org/project/ustream-ssl, carried by openwrt/openwrt until upstreamed.

Problem: OpenSSL 3.0 treats a peer TCP `FIN` without a preceding TLS `close_notify` alert as a fatal protocol error in `SSL_read()`, unlike OpenSSL 1.1 and `ustream-ssl`'s mbedTLS backend. Servers that close the connection immediately after transmitting a complete HTTP response body cause `uclient` to report a connection error instead of completion.

Why it matters here: HTTPS downloads via `uclient` against standard HTTP/1.1 `Connection: close` servers must succeed while still detecting truncated bodies via HTTP `Content-Length` or chunked framing.

What the patch does: `ustream-openssl.c` sets `SSL_OP_IGNORE_UNEXPECTED_EOF` on the `SSL_CTX` when available, leaving truncation detection to the HTTP framing layer.

Verification log: `uclient` completes full `Content-Length` and chunked HTTPS transfers cleanly when peers close TCP without `close_notify`, while still failing truncated transfers.

### busybox: printf: guard null pointer before width/precision subtraction

Patch: `patches/openwrt/0055-busybox-printf-do-not-subtract-from-a-null-pointer.patch` (adds `package/utils/busybox/patches/800-printf-do-not-subtract-from-a-null-pointer.patch`), for busybox, carried by openwrt/openwrt until upstreamed.

Problem: `print_direc()` in `coreutils/printf.c` distinguishes a `*` width specifier from `.*` precision by evaluating `if (have_width - 1 == have_prec)` when `have_width = strchr(format, '*')` is `NULL`, performing pointer subtraction on `NULL` (undefined behavior).

Why it matters here: Every shell init script and tool invoking `printf` without `*` traps hundreds of times per boot in the `ubsan` profile (`docs/undefined-behavior.md`).

What the patch does: `coreutils/printf.c` checks `if (have_width && have_width - 1 == have_prec)`.

Verification log: BusyBox `printf` executes with zero UBSan traps across boot and all test suites.

### ucode: ubus: read blobmsg scalars via alignment-safe libubox accessors

Patch: `patches/openwrt/0056-ucode-ubus-read-blob-values-without-assuming-alignme.patch` (adds `package/utils/ucode/patches/120-ubus-read-blob-values-without-assuming-their-alignment.patch`), for github.com/ucode-lang/ucode, carried by openwrt/openwrt until upstreamed.

Problem: `blob_to_ucv()` in `ucode`'s `lib/ubus.c` dereferences `*(uint64_t *)data` directly for `BLOBMSG_TYPE_INT64` and `BLOBMSG_TYPE_DOUBLE` attributes, even though blobmsg payloads are only 4-byte aligned—triggering misaligned-access undefined behavior.

Why it matters here: LuCI's `uhttpd` ucode handlers and `orbyt-metrics` decode 64-bit `ubus` replies continuously (`docs/undefined-behavior.md`).

What the patch does: `lib/ubus.c` reads `BOOL`, `INT16`, `INT32`, `INT64` and `DOUBLE` attributes through `blobmsg_get_bool()`, `blobmsg_get_u16()`, `blobmsg_get_u32()`, `blobmsg_get_u64()` and `blobmsg_get_double()`.

Verification log: `uhttpd` ucode endpoints and `orbyt-metrics` decode 64-bit `ubus` replies with zero UBSan traps on both boards.

### ucode: program: skip fwrite on empty bytecode vectors with null data

Patch: `patches/openwrt/0057-ucode-write-an-empty-vector-without-a-null-pointer.patch` (adds `package/utils/ucode/patches/130-program-write-an-empty-vector-without-a-null-pointer.patch`), for github.com/ucode-lang/ucode, carried by openwrt/openwrt until upstreamed.

Problem: `_write_vector()` in `program.c` calls `fwrite(data, itemsize, count, file)` unconditionally even when `count == 0` and `data == NULL` (as occurs for empty line-info vectors when `ucode -c` re-emits stripped precompiled templates). Passing `NULL` to `fwrite` violates its `nonnull` C contract and traps under GCC 15 UBSan.

Why it matters here: Precompiling LuCI ucode templates triggers `nonnull` traps in `ubsan` builds without this guard (`docs/undefined-behavior.md`).

What the patch does: `_write_vector()` calls `fwrite(data, itemsize, count, file)` only when `count` is non-zero, matching `write_vallist()`.

Verification log: `ucode -c` compiles and rewrites stripped bytecode templates with zero UBSan traps and identical output bytes.

### firewall4: delete only table inet fw4 on service stop

Patch: `patches/openwrt/0060-firewall4-a-stop-leaves-other-programs-tables.patch` (adds `package/network/config/firewall4/patches/100-init-stop-with-fw4-s-own-table-alone.patch`), for git.openwrt.org/project/firewall4, carried by openwrt/openwrt until upstreamed.

Problem: `/etc/init.d/firewall`'s `stop_service()` runs `fw4 flush`, which executes `nft flush ruleset` and destroys every nftables table in the kernel, whereas `start_service()` runs `fw4 start` and recreates `table inet fw4` alone—wiping tables owned by `einat`, `sing-box` and `netavark`.

Why it matters here: Stopping and starting `firewall` must not silently destroy NAT, transparent proxy redirection or container networking tables maintained by running daemons (`network/nat`, `network/transparent-proxy`, `services/containers`).

What the patch does: `stop_service()` invokes `fw4 stop` instead of `fw4 flush`, deleting only `table inet fw4`.

Verification log: Running `/etc/init.d/firewall stop` followed by `start` removes and restores `table inet fw4` while leaving `einat`, `sing-box` and `netavark` tables intact.

### netifd: use container_of_safe on nullable vlist callback pointers

Patch: `patches/openwrt/0061-netifd-take-container_of_safe-of-nodes-that-may-be-n.patch` (adds `package/network/config/netifd/patches/100-netifd-take-container_of_safe-of-nodes-that-may-be-null.patch`), for git.openwrt.org/project/netifd, carried by openwrt/openwrt until upstreamed.

Problem: In `netifd`, `vlist` update callbacks receive `node_old == NULL` on insertion and `node_new == NULL` on deletion (and `interface_update_prefix` can receive `tree == NULL`), yet four callbacks evaluate `container_of()` before checking for `NULL`—performing null-pointer arithmetic that traps under UBSan.

Why it matters here: Without this fix, `netifd` traps when adding a delegated IPv6 prefix in the `ubsan` profile and network interfaces never come up (`docs/undefined-behavior.md`).

What the patch does: `interface_update()`, `interface_update_proto_neighbor()`, `__interface_update_route()` and `interface_update_prefix()` use `container_of_safe()`, preserving `NULL` cleanly.

Verification log: `netifd` brings up WAN, LAN and IPv6 prefix delegation with zero UBSan traps on both boards.

### qosify: push configuration via ubus.object.add trigger instead of service_running

Patch: `patches/openwrt/0062-qosify-configure-the-daemon-whenever-it-comes-up.patch`, for openwrt/openwrt.

Problem: `qosify.init` defines `service_running()`, waiting up to 10 seconds for the `qosify` ubus object and running `reload_service`. While `procd` invokes `running` after start and respawn, every status query (`/etc/init.d/qosify running` and `rpcd`'s `rc list` on LuCI's Startup page) also executes `service_running()`, resetting and re-pushing the entire QoS configuration on read-only status checks.

Why it matters here: `qosify` shapes WAN traffic on every image (`network/qos`), and querying service status from LuCI or CLI must never reset active shaping state.

What the patch does: `qosify.init` removes `service_running()` and registers `procd_add_reload_object_trigger qosify` in `service_triggers()`, reloading configuration strictly when the `qosify` ubus object registers at boot, manual start or respawn.

Verification log: `tests/network/test_qos.py` verifies shaping after boot and after daemon respawn, and confirms `/etc/init.d/qosify running` and `rc list` emit zero `ubus` configuration resets.

### qosify: reinitialize shaping when an interface's netdev ifindex changes

Patch: `patches/openwrt/0063-qosify-start-an-interface-anew-on-a-replaced-device.patch` (adds `package/network/config/qosify/patches/100-interface-start-an-interface-anew-on-a-replaced-device.patch`), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until upstreamed.

Problem: When a point-to-point netdev such as `pppoe-wan` tears down and reconnects under the same name before `qosify` processes serialized hotplug notifications, `qosify` sees `iface->active` with matching `ifname` and skips setup, leaving the new kernel netdev without CAKE qdiscs or BPF classifiers.

Why it matters here: PPPoE WAN redials under load must always restore CAKE shaping and DSCP classification (`network/qos`, `network/wan`).

What the patch does: `interface.c` records `iface->ifindex = if_nametoindex(iface->ifname)` during `interface_start` and stops and restarts the interface in `interface_set_device` whenever `ifname` or `ifindex` changes.

Verification log: Repeated PPPoE redials under heavy CPU load consistently reattach `qosify` qdiscs and classifiers to the replacement `pppoe-wan` netdev (`tests/network/test_qos.py`).

### qosify: dns: align packet receive buffer with NET_IP_ALIGN

Patch: `patches/openwrt/0064-qosify-dns-receive-packets-with-the-IP-header-aligne.patch` (adds `package/network/config/qosify/patches/101-dns-receive-packets-with-the-IP-header-aligned.patch`), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until upstreamed.

Problem: `qosify_dns_socket_cb()` receives Ethernet frames at offset `0` of `uint8_t buf[8192]`, placing the IPv4/IPv6 header at offset 14 (2 bytes off 4-byte alignment) and casting it to `struct ip *` or `struct ip6_hdr *`—a misaligned access that traps under UBSan.

Why it matters here: `qosify` inspects DNS replies on every image (`docs/undefined-behavior.md`, `network/qos`).

What the patch does: `dns.c` aligns `buf[2 + 8192]` to 4 bytes and receives packets at `buf + 2` (`NET_IP_ALIGN`), keeping the IP header 4-byte aligned with or without 802.1Q VLAN tags.

Verification log: DNS reply inspection in `qosify` executes with zero UBSan traps across both boards.

### qosify: attach classifiers via tcx links and learn DNS per device

Patch: `patches/openwrt/0065-qosify-attach-as-tcx-links-learn-DNS-names-on-each-d.patch` (adds `102-dns-learn-from-a-packet-socket-on-each-device.patch` and `103-interface-attach-the-classifiers-as-tcx-links.patch`), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until upstreamed.

Problem: `qosify` attaches BPF classifiers as legacy `cls_bpf` filters under `clsact`, mirrors DNS replies through flower filters to `ifb-dns` (parsing all frames as Ethernet, which fails on L3 `pppoe-wan` devices without link headers), and leaves qdiscs/filters behind if killed. Attaching ingress redirection inside `tcx` would also short-circuit subsequent `tcx` links such as `honk`'s WAN ingress program.

Why it matters here: On Orbyt's WAN (`network/tc-hook-order`, `network/qos`), `einat`, `qosify` and `honk` share `tcx` in deterministic order, DNS classification rules must work on L3 `pppoe-wan`, and killing `qosify` must clean up its kernel links automatically.

What the patches do:

- `102`: Replaces `ifb-dns` and flower redirect filters with a per-device `AF_PACKET` socket (`SOCK_RAW` on Ethernet to preserve inner VLAN headers, `SOCK_DGRAM` on L3 devices such as `pppoe-wan`) filtered by classic BPF for inbound UDP port 53 replies with `PACKET_IGNORE_OUTGOING` and `ULOOP_ERROR_CB` handling.
- `103`: Attaches classifiers as `tcx` links (`BPF_F_AFTER`, falling back to `cls_bpf` when `tcx` is disabled or unsupported), while keeping ingress shaping redirection under `clsact` so all `tcx` ingress programs run before packets redirect to the `ifb` (prepending an Ethernet header with `overhead 0` on L3 devices). `qosify.init` passes the boolean `tcx` option through.

Verification log: `tests/network/test_tc_hook_order.py` and `tests/network/test_qos.py` verify `einat` running first in `tcx` followed by `qosify` and `honk` (with `clsact` ingress redirection running after all `tcx` links), `dns:` rule matching over `pppoe-wan`, ingress shaping via `ifb`, automatic link cleanup on kill and the `tcx=0` `clsact` fallback on both boards.

### qosify: report each active interface's actual ifb name in status

Patch: `patches/openwrt/0066-qosify-show-each-interface-s-ifb-as-the-daemon-repor.patch` (adds `package/network/config/qosify/patches/104-interface-report-each-interface-s-ifb-in-its-status.patch`), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until upstreamed.

Problem: `qosify-status` guesses an interface's ingress device as `printf %.16s "ifb-$ifname"`, whereas `qosify` constructs `ifb` names from the first two and last nine characters when `ifname` is 12–15 characters long, causing `qosify-status` to query a non-existent device.

Why it matters here: Ingress shaping diagnostics must query the actual `ifb` netdev created by `qosify` regardless of interface name length.

What the patch does: `__qosify_iface_status()` in `interface.c` includes `"ifb"` in `ubus call qosify status` for active ingress-shaped interfaces, and `qosify-status` reads that field directly.

Verification log: `qosify-status` displays ingress CAKE statistics accurately for interfaces of any valid `IFNAMSIZ` length.

### odhcp6c: avoid zero-length VLA when sending Solicit without IA_NA addresses

Patch: `patches/openwrt/0067-odhcp6c-no-variable-length-array-of-zero-IA_NA-addre.patch` (adds `package/network/ipv6/odhcp6c/patches/101-dhcpv6-no-variable-length-array-of-zero-IA_NA-addresses.patch`), for git.openwrt.org/project/odhcp6c, carried by openwrt/openwrt until upstreamed.

Problem: `dhcpv6_send()` declares `struct dhcpv6_ia_addr ia_na_array[ia_na_entry_cnt]` when `ia_na_entry_cnt == 0` (such as on initial `Solicit` or prefix-only requests). Declaring a zero-length VLA in C is undefined behavior that traps under UBSan.

Why it matters here: `odhcp6c` traps on its very first WAN IPv6 `Solicit` in the `ubsan` profile without this fix (`docs/undefined-behavior.md`).

What the patch does: `src/dhcpv6.c` allocates `ia_na_array` with `alloca(ia_na_entry_cnt * sizeof(*ia_na_array))`—matching how `ia_pd` options are already allocated—and computes `ia_na_len` explicitly from `ia_na_entry_cnt`.

Verification log: `odhcp6c` completes DHCPv6 solicitation and prefix delegation with zero UBSan traps on both boards.

### dnsmasq: fail over immediately on ICMP ECONNREFUSED from dead upstream servers

Patch: `patches/openwrt/0068-dnsmasq-go-on-at-once-when-nothing-listens-at-a-serv.patch` (adds `package/network/services/dnsmasq/patches/250-Go-on-at-once-when-nothing-listens-at-a-server.patch`), for dnsmasq, carried by openwrt/openwrt until upstreamed.

Problem: When an upstream DNS server's port is closed, the kernel delivers `ECONNREFUSED` on `dnsmasq`'s connected UDP socket, which `reply_query()` ignores—stalling the client until its multi-second retry timeout before `--strict-order` advances to the next server. In `--strict-order` mode, `forward_query()` also silently drops `REFUSED`/`SERVFAIL` from the final server instead of returning it to the client.

Why it matters here: Orbyt places the local proxy resolver ahead of WAN DNS servers with `strictorder`; when the proxy backend is stopped or restarting, LAN queries must fail over in milliseconds rather than stalling for 5 seconds per lookup (`network/dns`).

What the patch does: `src/forward.c` handles `errno == ECONNREFUSED` in `reply_query()` by synthesizing `REFUSED` for pending queries on that socket via `server_refused()` / `server_replied()`, advancing immediately to the next server (or returning the final server's error to the client under `--strict-order`) while ignoring late refusals from servers already passed, and clears the query saved for `resend_query()` before it overwrites the packet buffer.

Verification log: `tests/network/test_dns.py` verifies sub-second fallback to WAN DNS resolvers when the local proxy resolver port is closed on both boards.

### dnsmasq: never block in recvfrom() on an upstream server's socket

Patch: `patches/openwrt/0069-dnsmasq-never-block-in-recvfrom-on-a-server-s-socket.patch` (adds `package/network/services/dnsmasq/patches/260-Never-block-in-recvfrom-on-a-server-s-socket.patch`), for dnsmasq, carried by openwrt/openwrt until upstreamed.

Problem: `random_sock()` in `src/forward.c` leaves the connected UDP sockets to upstream servers blocking. When `poll()` reports `POLLERR` for a pending `ECONNREFUSED`, a netlink route event handled earlier in the same main-loop turn calls `resend_query()`, whose `send()` consumes that error; `reply_query()` then blocks in `recvfrom()` forever, stopping DNS and DHCP while `procd` still reports the service as running.

Why it matters here: The proxy's DNS port (`127.0.0.1#5353`) is closed whenever the proxy is stopped or still starting, which at boot coincides with container bridges, tunnels and PPPoE links coming up (`network/dns`).

What the patch does: `random_sock()` passes each socket through `fix_fd()` to make it non-blocking, and `resend_query()` hands an `ECONNREFUSED` that its `send()` returns to `server_refused()`, as `reply_query()` does, so the query advances to the next server.

Verification log: With port 5353 closed, stopping `dnsmasq` with `SIGSTOP`, queueing one query and one link's route event, and resuming it blocks the unpatched daemon in `recvfrom()` in 40 of 40 trials; the patched daemon answers all 40 queries through the next server within milliseconds. `tests/network/test_dns.py` repeats the trial on both boards.

### dnsmasq: keep the spare address list intact across ENOBUFS retries

Patch: `patches/openwrt/0070-dnsmasq-no-endless-loop-when-netlink-loses-a-message.patch` (adds `package/network/services/dnsmasq/patches/270-Keep-the-spare-addresses-when-netlink-loses-a-message.patch`), for dnsmasq, carried by openwrt/openwrt until upstreamed.

Problem: `enumerate_interfaces()` in `src/network.c` restarts when `iface_enumerate()` reports a lost netlink message (`ENOBUFS`), but reuses the head of the spare `addrlist` entries from before its callbacks took entries from it. Entries in use are then also spare, `daemon->interface_addrs` becomes circular, and the next walk along it never ends: `dnsmasq` occupies a CPU core and answers neither DNS nor DHCP.

Why it matters here: Proxy restarts, container networks and prefix changes add and remove many routes and addresses at once, and one overflow of `dnsmasq`'s netlink receive buffer during an address listing must not disable the LAN.

What the patch does: `enumerate_interfaces()` takes the list head back from the callbacks (`spare = param.spare`) before it decides whether to start over.

Verification log: In a network namespace where 950 addresses and routes change per round while `SIGSTOP` holds every other round back from `dnsmasq`, the unpatched daemon spins at full CPU within 45 seconds and stops answering; the patched daemon keeps answering through 915 rounds and returns to idle.

### dropbear: set keep_descendants so restarts preserve active SSH sessions

Patch: `patches/openwrt/0071-dropbear-keep-the-sessions-when-the-server-restarts.patch`, for openwrt/openwrt.

Problem: Because `dropbear` forks per-session child processes inside its `procd` instance cgroup, `procd`'s cgroup cleanup on instance exit kills every active SSH session whenever `dropbear` restarts on a UCI change.

Why it matters here: Pushing SSH configuration updates over SSH (`ops/config-push`) must never terminate the active SSH session applying the update.

What the patch does: `dropbear.init` sets `procd_set_param keep_descendants 1` on each `dropbear` instance so restarts replace only the listener daemon while full system shutdown still closes sessions via `shutdown()`.

Verification log: Reloading or restarting `/etc/init.d/dropbear` over an active SSH connection keeps the session alive while restarting the listener.

### ppp: pppoe: validate serviceName length before 16-bit truncation

Patch: `patches/openwrt/0072-ppp-pppoe-check-a-service-name-s-length-before-trunc.patch` (adds `package/network/services/ppp/patches/209-pppoe-check-a-service-name-s-length-before-truncating-it.patch`), for ppp-project/ppp, carried by openwrt/openwrt until upstreamed.

Problem: `sendPADI` and `sendPADR` in `pppd/plugins/pppoe/discovery.c` cast `strlen(conn->serviceName)` to 16-bit `UINT16_t` before invoking `CHECK_ROOM`, and `sendPADI` then calls `memcpy` with the full `strlen()`. A `serviceName` >= 65532 bytes wraps `UINT16_t`, bypasses `CHECK_ROOM` and overflows the 1528-byte stack packet buffer.

Why it matters here: `pppoe.so` is compiled at `-O3` into every image (`docs/undefined-behavior.md`), where stack-buffer overflow paths found during `-Warray-bounds` review are fixed rather than left latent.

What the patch does: Both `sendPADI` and `sendPADR` run `CHECK_ROOM(cursor, packet.payload, len + TAG_HDR_SIZE)` on the untruncated `size_t len` before casting to `UINT16_t`, and `sendPADI` copies `namelen` bytes.

Verification log: `pppd` with `pppoe.so` compiles cleanly at `-O3` without `-Warray-bounds` hazards and dials PPPoE WAN sessions across all network tests.

### ppp: pppd: compute get_host_seed in unsigned arithmetic

Patch: `patches/openwrt/0073-ppp-pppd-hash-the-host-name-without-signed-overflow.patch` (adds `package/network/services/ppp/patches/210-pppd-hash-the-host-name-without-signed-overflow.patch`), for ppp-project/ppp, carried by openwrt/openwrt until upstreamed.

Problem: `get_host_seed()` in `pppd/sys-linux.c` hashes `hostname` using signed `int h` (`h = h * 37 + *p` starting from `407`), overflowing signed 32-bit `int` for any hostname of 7 or more characters (such as `OpenWrt`) and trapping in `magic_init()` under UBSan.

Why it matters here: Without this fix, `pppd` traps on every startup in the `ubsan` profile and the PPPoE WAN never connects (`docs/undefined-behavior.md`).

What the patch does: `get_host_seed()` computes `h` as `unsigned int` over `(unsigned char) *p` and casts the final result back to `int`.

Verification log: `pppd` starts and establishes PPPoE WAN sessions with zero UBSan traps on both boards.

### uhttpd: reload on acme.issue events as well as acme.renew

Patch: `patches/openwrt/0074-uhttpd-reload-when-a-certificate-is-issued.patch`, for openwrt/openwrt.

Problem: `uhttpd.init` registers a raw trigger for `acme.renew` but not `acme.issue`. When `uhttpd` is configured to use an ACME certificate path before initial issuance completes, the first `acme.issue` event leaves `uhttpd` serving its old or self-signed certificate until manual reload or renewal months later.

Why it matters here: `config-push` configures `uhttpd` and `acme` together (`services/certificates`), so initial certificate issuance must activate HTTPS immediately.

What the patch does: `service_triggers()` in `uhttpd.init` adds `procd_add_raw_trigger acme.issue 5000 /etc/init.d/uhttpd reload` alongside `acme.renew`.

Verification log: `tests/services/test_certificates.py` verifies that `uhttpd` automatically reloads and serves a newly issued ACME certificate without manual intervention.

### uhttpd: do not overwrite certificates installed while generating self-signed keys

Patch: `patches/openwrt/0075-uhttpd-keep-a-certificate-that-came-while-it-made-it.patch`, for openwrt/openwrt.

Problem: When `UHTTPD_CERT` or `UHTTPD_KEY` is missing at start, `generate_keys()` generates `${UHTTPD_KEY}.new` and `${UHTTPD_CERT}.new` and unconditionally `mv`s them over `$UHTTPD_KEY` and `$UHTTPD_CERT`—overwriting symlinks that an ACME client placed at those paths while key generation was running.

Why it matters here: Concurrent startup of `uhttpd` and `acme-acmesh` during `config-push` must never clobber freshly linked ACME certificates with self-signed fallbacks (`services/certificates`).

What the patch does: After `openssl req` finishes in `generate_keys()`, `uhttpd.init` rechecks `[ -s "$UHTTPD_CERT" -a -s "$UHTTPD_KEY" ]` and removes the temporary `.new` files without overwriting if a valid pair appeared meanwhile.

Verification log: Completing ACME symlink installation while `generate_keys()` is mid-execution leaves the ACME symlinks intact and discards the temporary self-signed files.

## The packages series

### golang: derive GOARM64 from the target cores in TARGET_CFLAGS

Patch: `patches/packages/0001-golang-take-GOARM64-from-TARGET_CFLAGS-cores.patch`, for openwrt/packages.

Problem: `golang-values.mk` computes `GOARM64` from `CONFIG_CPU_TYPE` alone. On targets such as `rockchip/armv8` where `CONFIG_CPU_TYPE` is `generic` and board-specific cores are passed via `-mcpu=` in `CONFIG_EXTRA_OPTIMIZATION`—including GCC big.LITTLE pairs such as `-mcpu=cortex-a76.cortex-a55`—Go packages always fall back to `v8.0`.

Why it matters here: The NanoPi R6S's Cortex-A76 and Cortex-A55 cores implement Armv8.2-A LSE atomics, which Go packages (`tailscale`, `podman`, `cloudflared`, `sing-box`) emit directly when built with `GOARM64=v8.2` (`firmware/toolchain`, `docs/optimization.md`).

What the patch does: `golang-values.mk` extracts the core list from the last `-mcpu=` flag in `TARGET_CFLAGS` (falling back to `CONFIG_CPU_TYPE`), strips `+feature` modifiers, splits big.LITTLE `.` pairs, and selects the lowest architecture level across the named cores (`v8.0` when any core is baseline or unrecognized, such as `generic`).

Verification log: `GO_ARM64` evaluates to `v8.0` for R4S (`cortex-a72.cortex-a53`) and `v8.2` for R6S (`cortex-a76.cortex-a55`), verified by `tests/firmware/test_toolchain.py`.

### db: forward all -fsanitize* options through dist/ltmain.sh

Patch: `patches/packages/0002-db-pass-every-sanitizer-option-through-its-libtool.patch` (adds `libs/db/patches/170-ltmain-pass-every-sanitizer-option-through-to-the-link.patch`), for Berkeley DB, carried by openwrt/packages until upstreamed.

Problem: `db` generates its `libtool` from `dist/ltmain.sh` (outside top-level `autoreconf` scanning), which strips `-fsanitize-trap=*` from link commands. Under LTO in the `ubsan` profile, linking `libdb` fails with undefined references to `libubsan`.

Why it matters here: `db` builds in CI `ubsan` package coverage (`docs/undefined-behavior.md`).

What the patch does: `dist/ltmain.sh` passes `-fsanitize*` and `-fno-sanitize*` options through `func_mode_link` to the compiler driver.

Verification log: `db` configures and links cleanly under LTO in the `ubsan` profile with trapping checks and zero `libubsan` calls.

### libcap-ng: update to 0.9.6

Patch: `patches/packages/0003-libcap-ng-update-to-0.9.6.patch`, for openwrt/packages.

Problem: The feed packages `libcap-ng` 0.8.4 from a legacy tarball URL, missing upstream fixes in 0.9.x that preserve existing securebits in `capng_lock()`, handle V3 file capabilities accurately and update supplementary groups thread-safely in `capng_change_id()`.

Why it matters here: Container and privilege-drop utilities rely on `libcap-ng` for capability bounding and UID/GID transitions.

What the patch does: `libs/libcap-ng/Makefile` updates to tag `v0.9.6` on GitHub and creates the empty `NEWS` file expected by `automake` during `Build/Prepare` and `Host/Prepare` (matching upstream's `autogen.sh`).

Verification log: `libcap-ng` 0.9.6 builds cleanly with LTO and musl for both host and target.

### acme-common: default key_type to ec384

Patch: `patches/packages/0004-acme-common-make-ECDSA-P-384-keys-by-default.patch`, for openwrt/packages.

Problem: `acme.sh` 3.1.8 rejects new `ec-256` key generation unless `--force` is passed, following Let's Encrypt's recommendation to use P-384. Because `acme-common` defaults `key_type` to `ec256` and `acme-acmesh` passes `--keylength` from `key_type`, certificates that omit `key_type` fail initial issuance (`--keylength ec-256 is no longer recommended`).

Why it matters here: Certificates configured without an explicit `key_type` must issue cleanly out of the box (`services/certificates`).

What the patch does: `acme.init` changes the default `key_type` fallback (and deprecation hint) from `ec256` to `ec384` and bumps `acme-common` `PKG_VERSION` to `1.5.4`.

Verification log: Default ACME configurations issue ECDSA P-384 certificates cleanly via `acme-acmesh` (`tests/services/test_certificates.py`).

### acme-acmesh: pass curl HTTP headers via a mode-0600 temporary file

Patch: `patches/packages/0005-acme-acmesh-keep-request-headers-off-curl-s-command-.patch` (adds `net/acme-acmesh/patches/100-curl-take-the-request-headers-from-a-file.patch`), for acmesh-official/acme.sh, carried by openwrt/packages until upstreamed.

Problem: `acme.sh` passes `_H1`..`_H5` to `curl` via `-H` command-line arguments. DNS-01 providers place API credentials in those headers (such as `Authorization: Bearer <token>` for `dns_cf`), exposing secret tokens in `/proc/<pid>/cmdline` to all local processes while requests are in flight.

Why it matters here: DNS API tokens used for certificate issuance must never appear in any process's command-line arguments (`services/certificates`).

What the patch does: `acme.sh` writes non-empty `_H1`..`_H5` headers under `umask 077` to a temporary file, passes `-H "@$_curl_headers_file"` (`curl` >= 7.55) in both `_post` and `_get`, and removes the file immediately after each `curl` invocation.

Verification log: `tests/services/test_certificates.py` (`No process's arguments`) holds DNS API responses open while sampling `/proc/*/cmdline` and verifies zero credential leakage.

### acme-acmesh: replace pre-existing or dangling paths when linking issued certificates

Patch: `patches/packages/0006-acme-acmesh-replace-whatever-stands-at-a-certificate.patch`, for openwrt/packages.

Problem: `link_certs()` in `net/acme-acmesh/files/hook.sh` creates symlinks under `/etc/ssl/acme` only when `[ ! -e ... ]`. If `uhttpd` started before initial issuance and wrote self-signed files at those paths—or if a dangling symlink remained (`[ ! -e ]` is true, causing plain `ln -s` to fail)—the newly issued certificate is never linked.

Why it matters here: `config-push` configures `uhttpd` and `acme` together, so `uhttpd` can start before the first ACME order completes (`services/certificates`).

What the patch does: `link_certs()` replaces the conditional `ln -s` checks with unconditional `ln -sf` calls for the certificate, key and chain links in `/etc/ssl/acme`.

Verification log: `tests/services/test_certificates.py` (`Served once issued`) verifies that ACME symlinks atomically replace pre-existing self-signed files and `uhttpd` serves the issued certificate.

### acme-acmesh: retain only the most recent failed issuance directory per domain

Patch: `patches/packages/0007-acme-acmesh-keep-the-state-of-the-last-failed-issuan.patch`, for openwrt/packages.

Problem: When an issuance attempt fails without a staging fallback, `hook.sh` moves `$domain_dir` to `$domain_dir.failed-$(date +%s)` and never prunes prior `.failed-*` directories. Nightly retries for an undelegated domain or expired token accumulate unbounded state directories across upgrades.

Why it matters here: Repeated ACME issuance failures must not leak unbounded files in persistent `/etc/acme` configuration storage (`services/certificates`).

What the patch does: `hook.sh` removes any earlier `"$domain_dir".failed-*` directories before moving the latest failed state directory aside for inspection.

Verification log: Repeated failed ACME runs leave at most one `.failed-<timestamp>` directory per domain.

### cloudflared: pass the tunnel token via TUNNEL_TOKEN instead of argv

Patch: `patches/packages/0008-cloudflared-give-the-tunnel-token-in-the-environment.patch`, for openwrt/packages.

Problem: `cloudflared.init` appends `--token "$token"` to the daemon's command line, exposing the secret tunnel credential in `/proc/<pid>/cmdline` to every local user for the lifetime of the process.

Why it matters here: Cloudflare tunnel tokens grant full tunnel origin registration and must never appear in process arguments (`services/cloudflare-tunnel`).

What the patch does: `cloudflared.init` passes `procd_set_param env TUNNEL_TOKEN="$token"`, which `cloudflared` reads identically to `--token` while redacting it from startup logs and keeping `/proc/<pid>/environ` readable only by the service user.

Verification log: `tests/services/test_cloudflare_tunnel.py` verifies zero token exposure in `/proc/*/cmdline`, confirms token rotation via `reload_config` restarts the connector with the new environment, and verifies `config-push` secret delivery.

### cloudflared: disable unbounded /var/log/cloudflared.log in default config

Patch: `patches/packages/0009-cloudflared-log-to-the-system-log-alone-by-default.patch`, for openwrt/packages.

Problem: `cloudflared.config` sets `option logfile '/var/log/cloudflared.log'` by default. Because `cloudflared` never rotates a single `logfile` and `/var/log` resides on `tmpfs`, the file grows in RAM indefinitely—especially during WAN outages—duplicating lines already captured from stderr by `procd`'s fixed-size syslog ring.

Why it matters here: Long-running services must never consume unbounded RAM under `/var/log` (`services/cloudflare-tunnel`).

What the patch does: `cloudflared.config` comments out `option logfile '/var/log/cloudflared.log'`, leaving file logging opt-in while `procd` forwards stderr to syslog.

Verification log: `tests/services/test_cloudflare_tunnel.py` (`Logged to the system log`) verifies tunnel events appear in `logread` with no `/var/log/cloudflared.log` file created.

### cloudflared: respawn the tunnel connector indefinitely across outages

Patch: `patches/packages/0010-cloudflared-respawn-the-connector-without-a-limit.patch`, for openwrt/packages.

Problem: When DNS or WAN connectivity is unavailable at startup, `cloudflared` exits after ~30 seconds expecting its service supervisor to retry. Default `procd_set_param respawn` abandons the service permanently after 6 exits within the 3600-second threshold (~3.5 minutes of WAN outage).

Why it matters here: A Cloudflare tunnel provides remote management access and must recover automatically after arbitrarily long WAN or DNS outages (`services/cloudflare-tunnel`).

What the patch does: `cloudflared.init` sets `procd_set_param respawn 3600 5 0` (`0` = unlimited retries, 5-second retry delay).

Verification log: `tests/services/test_cloudflare_tunnel.py` (`Dialed after its names could not be resolved`) blocks edge DNS past 6 exit cycles and verifies the connector still dials and connects once DNS recovers.

### cloudflared: drop privileges to a dedicated user with empty capabilities

Patch: `patches/packages/0011-cloudflared-run-the-connector-as-a-user-of-its-own.patch`, for openwrt/packages.

Problem: `cloudflared` runs as `root` with full Linux capabilities even though it operates purely as an outbound client on unprivileged ports reading `TUNNEL_TOKEN` (or `/etc/cloudflared` credentials).

Why it matters here: Internet-facing tunnel connectors must run unprivileged with zero Linux capabilities and `no_new_privs` (`services/cloudflare-tunnel`).

What the patch does: `net/cloudflared/Makefile` declares `USERID:=cloudflared:cloudflared` and installs an empty capability set `/etc/capabilities/cloudflared.json`; `cloudflared.init` grants group read on `/etc/cloudflared` for locally managed tunnels, prepares any opt-in `logfile` ownership, and runs the daemon under `procd_add_jail` as `cloudflared:cloudflared` with empty capabilities and `no_new_privs 1`.

Verification log: `tests/services/test_cloudflare_tunnel.py` (`The connector without privileges`) verifies non-root UID/GID, zero effective/permitted/bounding capabilities and `NoNewPrivs: 1` on the running connector.

### ddns-scripts: keep credentials out of awk and sed command-line arguments

Patch: `patches/packages/0012-ddns-scripts-no-password-on-awk-s-or-sed-s-command-l.patch`, for openwrt/packages.

Problem: `urlencode()` passes its input string to `awk -v str="$2"`, and `write_log()` redacts passwords from log lines with `sed -e "s/$URL_PASS/***PW***/g"`. Both place the plaintext or URL-encoded DDNS password/token in process arguments readable via `/proc/<pid>/cmdline` on every startup and log line.

Why it matters here: Dynamic DNS API tokens must never appear in any process's command-line arguments (`services/dynamic-dns`).

What the patch does: `dynamic_dns_functions.sh` passes input strings to `awk` via environment variables (`__STR` / `__PW` read from `ENVIRON`, readable only by `root`), avoiding `-v` escape mangling on backslashes and performing literal substring redaction inside `awk` without `sed` regex metacharacter hazards.

Verification log: `tests/services/test_dynamic_dns.py` (`No process's arguments`) records `awk` and `sed` invocations across DDNS updates and confirms zero credential exposure.

### ddns-scripts: cloudflare: pass authentication headers to cURL in a root-only file

Patch: `patches/packages/0013-ddns-scripts-cloudflare-pass-cURL-its-headers-in-a-f.patch`, for openwrt/packages.

Problem: `update_cloudflare_com_v4.sh` appends `Authorization: Bearer $password` or `X-Auth-Key: $password` directly to `curl`'s `--header` command-line arguments, exposing Cloudflare credentials in `/proc/<pid>/cmdline` while HTTPS requests run.

Why it matters here: Cloudflare DNS tokens used by DDNS must never appear in process arguments (`services/dynamic-dns`).

What the patch does: `update_cloudflare_com_v4.sh` writes request headers under `umask 077` to `$ddns_rundir/$SECTION_ID.hdr` before each `curl` call, passes `--header @$__HDRFILE`, and removes the file immediately after `eval "$__RUNPROG"`.

Verification log: `tests/services/test_dynamic_dns.py` holds Cloudflare API responses open while inspecting `/proc/*/cmdline` and verifies zero token leakage.

### ddns-scripts: stop any existing updater before starting on hotplug ifup

Patch: `patches/packages/0014-ddns-scripts-restart-an-updater-on-its-interface-s-i.patch`, for openwrt/packages.

Problem: `netifd` queues at most one pending hotplug event per interface while another hotplug script is executing. During a fast PPPoE redial while earlier hotplug scripts (such as `firewall` or IPv6 alias teardown) are still running, a queued `ifdown` event is overwritten by the subsequent `ifup`. Receiving `ifup` alone, `/etc/init.d/ddns start` sees an unchanged running `procd` instance and does nothing, leaving the updater asleep on the stale IP until its 10-minute timer expires.

Why it matters here: WAN PPPoE redials on loaded systems must update DDNS records immediately without waiting 10 minutes (`services/dynamic-dns`).

What the patch does: `net/ddns-scripts/files/etc/hotplug.d/iface/ddns` stops the section's updater and waits 1 second before starting it on `ifup`, unifying `ifup` and `ifupdate` handling.

Verification log: `tests/services/test_dynamic_dns.py` verifies immediate DDNS record refresh both on synthetic `ifup`-only hotplug events (`test_an_ifup_alone_has_the_record_checked`) and across loaded PPPoE redials.

### ksmbd-tools: export only mounted fstab shares and follow mount events

Patch: `patches/packages/0016-ksmbd-tools-share-only-what-is-mounted-start-once-it.patch`, for openwrt/packages.

Problem: `ksmbd.init` exports every configured share path regardless of whether its underlying `fstab` mount point is mounted, exposing the empty rootfs mount directory on flash when a USB disk is absent and continuing to serve detached paths after unmount.

Why it matters here: SMB shares reside on the removable `/mnt/data` USB disk (`services/file-sharing`) and must never expose the underlying flash directory or stay active when the disk is unmounted.

What the patch does: `ksmbd.init` calls `procd_set_triggers` first, registers both `procd_add_reload_mount_trigger` and `procd_add_reload_unmount_trigger` for each share path, skips unmounted shares via `procd_mountpoints_ready` in `smb_add_share`, and stops/skips starting `ksmbd` when all configured shares are waiting on mounts.

Verification log: `tests/services/file_sharing/test_shares.py` verifies `ksmbd` stays down without `/mnt/data`, starts automatically on hotplug mount, withdraws shares and port 445 on unmount, and handles nested mount points on both boards.

### ksmbd-tools: enable procd respawn on ksmbd.mountd

Patch: `patches/packages/0017-ksmbd-tools-respawn-the-user-space-server.patch`, for openwrt/packages.

Problem: `ksmbd.init` starts `/usr/sbin/ksmbd.mountd --n` without `procd_set_param respawn`. If `ksmbd.mountd` crashes or is killed, the kernel `ksmbd` module leaves TCP port 445 open while every SMB authentication and tree-connect handshake requiring user-space RPC fails silently.

Why it matters here: `ksmbd.mountd` must recover automatically from unexpected termination (`services/file-sharing`).

What the patch does: `start_service()` in `ksmbd.init` adds `procd_set_param respawn` to the `ksmbd.mountd` instance.

Verification log: Killing `ksmbd.mountd` causes `procd` to respawn it promptly, re-registering with the kernel module and serving new SMB logins (`tests/services/file_sharing/test_shares.py`).

### ksmbd-tools: reset the kernel SMB server only when generated configuration changes

Patch: `patches/packages/0018-ksmbd-tools-reset-the-server-only-for-a-new-configur.patch`, for openwrt/packages.

Problem: `ksmbd.init` unconditionally stops and unloads the kernel `ksmbd` module (and kills `ksmbd.mountd`) on every reload—including unrelated `dhcp` or `system` UCI commits and transient interface state changes—dropping all active SMB sessions and file transfers and incrementing `procd`'s crash counter.

Why it matters here: Unrelated UCI commits or interface events must not sever active SMB transfers (`services/file-sharing`).

What the patch does: `ksmbd.init` drops the unused `dhcp` reload trigger, resolves configured interface netdevs regardless of link state (refusing to start if the device list is empty so `ksmbd` never binds all interfaces by accident), compares `/etc/ksmbd/ksmbd.conf` against `/var/etc/ksmbd/ksmbd.conf.served`, and invokes `kill_server` only when the rendered configuration actually changed. The unmount trigger becomes `procd_add_restart_unmount_trigger`: a disk that drops out and returns within seconds leaves the configuration as it was, while the kernel still serves the mount that is gone.

Verification log: Unrelated UCI reloads leave `ksmbd` and active SMB transfers untouched, while share or global SMB changes, and a data disk that drops out for a moment, reset the kernel server cleanly (`tests/services/file_sharing/test_shares.py`).

### ksmbd-tools: find the running manager by a lock the kernel holds

Patch: `patches/packages/0019-ksmbd-tools-let-the-kernel-say-who-holds-the-lock.patch` (adds `net/ksmbd-tools/patches/050-tools-let-the-kernel-say-who-holds-the-lock.patch`), for ksmbd-tools, carried by openwrt/packages until upstreamed.

Problem: `ksmbd.mountd` writes its PID into `/run/ksmbd.lock`, never removes the file, and both it and the tools take any live process of that PID for the running manager. Once the PID belongs to another process, `ksmbd.mountd` refuses to start (`Reserved lock entry`) until `procd` gives up on it, and `ksmbd.adduser` sends that process `SIGHUP`, which ends most programs, while reporting that it has notified `ksmbd.mountd`.

Why it matters here: Every unmount of the data disk and every change of the shares ends `ksmbd.mountd` (`services/file-sharing`), and `config-push` runs `ksmbd.adduser` for each share user, whether file sharing runs or not.

What the patch does: The manager holds a write lock on the file for as long as it runs, which the kernel releases however the process ends; the tools ask the kernel for the lock's holder (`F_GETLK`) and signal nobody when there is none. The file still contains the manager's PID.

Verification log: `tests/services/file_sharing/test_shares.py` gives the lock file the PID of another process: `ksmbd.adduser` leaves that process alone, and the service starts beside it.

### miniupnpd: enable procd respawn on the daemon instance

Patch: `patches/packages/0021-miniupnpd-respawn-the-daemon.patch`, for openwrt/packages.

Problem: `miniupnpd.init` starts `miniupnpd` without `procd_set_param respawn`. If the daemon exits unexpectedly, its nftables rules remain active in `fw4` with no process expiring leases or answering UPnP/PCP/NAT-PMP clients.

Why it matters here: Port-mapping service must recover automatically from process termination while preserving active leases (`network/port-mapping`).

What the patch does: `upnpd()` in `miniupnpd.init` adds `procd_set_param respawn`, letting the respawned daemon reload active mappings from its lease file.

Verification log: `tests/network/test_port_mapping.py` (`The daemon killed`) kills `miniupnpd` with `SIGKILL` and verifies automatic respawn and continued port forwarding.

### miniupnpd: restore nftables port mappings after firewall4 reloads

Patch: `patches/packages/0022-miniupnpd-restore-the-mappings-after-an-fw4-reload.patch`, for openwrt/packages.

Problem: In `fw4` builds, `miniupnpd` populates chains inside `table inet fw4`, which `fw4` recreates empty on every firewall reload (including every WAN PPPoE dial and service firewall update). `miniupnpd` receives no notification and continues reporting leases whose nftables rules no longer exist.

Why it matters here: Active UPnP/PCP/NAT-PMP mappings must survive `fw4 reload` and WAN redials (`network/port-mapping`).

What the patch does: `miniupnpd-nftables` installs a `uci-defaults` script registering `/usr/share/miniupnpd/firewall.include` (`fw4_compatible=1`), which emits a `miniupnpd.flushed` `ubus` service event without blocking under `fw4`'s lock; `miniupnpd.init` triggers a debounced `restart` on `miniupnpd.flushed` so running instances reload their rules from `upnp.leases` and increment epoch.

Verification log: `tests/network/test_port_mapping.py` (`After a firewall reload`, `After a redial`) verifies mappings continue forwarding traffic across `fw4 reload` and PPPoE redials on both boards.

### miniupnpd: reject IPv6 PCP MAP pinholes to internal ports below 1024

Patch: `patches/packages/0023-miniupnpd-no-PCP-pinhole-to-a-port-below-1024.patch` (adds `net/miniupnpd/patches/100-pcpserver-no-pinhole-below-1024.patch`), for miniupnp/miniupnp, carried by openwrt/packages until upstreamed.

Problem: `CreatePCPMap_FW()` in `pcpserver.c` opens IPv6 firewall pinholes without checking `int_port` (because `upnppermissions` rules apply only to IPv4), allowing unauthenticated LAN hosts to expose privileged ports `< 1024` (SSH, SMB, DNS) to the internet, even though `miniupnpd`'s own IGD2 `AddPinhole` rejects `< 1024` in `PinholeVerification()`.

Why it matters here: `network/port-mapping` forbids unauthenticated mappings to ports below 1024 across both IPv4 and IPv6.

What the patch does: `CreatePCPMap_FW()` rejects `pcp_msg_info->int_port < 1024` (including wildcard `0`) with `PCP_ERR_NOT_AUTHORIZED` before probing or adding pinholes.

Verification log: `tests/network/test_port_mapping.py` (`A low port by PCP`) verifies IPv6 PCP requests for ports `< 1024` return `NOT_AUTHORIZED` while ports `>= 1024` succeed on both boards.

### miniupnpd: anchor port delimiter when removing leases from lease files

Patch: `patches/packages/0024-miniupnpd-remove-only-the-lease-of-the-port-itself.patch` (adds `net/miniupnpd/patches/101-remove-only-the-lease-of-the-port-itself.patch`), for miniupnp/miniupnp, carried by openwrt/packages until upstreamed.

Problem: `lease_file_remove()` matches lines starting with `"%s:%u"` without a trailing `:` delimiter, so deleting or renewing port `4000` also strips leases for ports `40000`..`40009`. `lease_file6_remove()` has the same unanchored `"%s;%s;%u"` prefix bug and additionally truncates its match buffer at 32 bytes—inside most IPv6 addresses—wiping unrelated pinholes across the subnet.

Why it matters here: Renewing or deleting one mapping must never drop other active mappings from the lease file read on firewall reloads (`network/port-mapping`).

What the patch does: `upnpredirect.c` appends `:` (`"%s:%u:"`) in `lease_file_remove()`, and `upnppinhole.c` widens `str` to 64 bytes and appends `;` (`"%s;%s;%u;"`) in `lease_file6_remove()`.

Verification log: Deleting or renewing port `4000` leaves leases on `40000`..`40009` intact across daemon restarts and firewall reloads (`tests/network/test_port_mapping.py`).

### netavark: place aardvark-dns in its own cgroup v2 directory on non-systemd hosts

Patch: `patches/packages/0025-netavark-give-aardvark-dns-its-own-cgroup-without-sy.patch` (adds `net/netavark/patches/010-aardvark-run-aardvark-dns-in-a-cgroup-of-its-own-without-systemd.patch`), for containers/netavark, carried by openwrt/packages until upstreamed.

Problem: `netavark` spawns `aardvark-dns` to outlive the `netavark` invocation and serve container DNS across all active pods. On systemd hosts it isolates `aardvark-dns` via `systemd-run --scope`, but without systemd it leaves `aardvark-dns` inside the calling service's cgroup. When a one-shot `procd` service starting pods finishes, `procd` kills remaining processes in that service cgroup, terminating `aardvark-dns` while leaving its stale PID file behind and breaking subsequent pod teardowns.

Why it matters here: `orbyt-containers` manages declarative Podman pods under `procd` (`services/containers`), where `aardvark-dns` must outlive the setup process.

What the patch does: On rootful cgroup v2 hosts without systemd, `src/dns/aardvark.rs` creates `/sys/fs/cgroup/aardvark-dns` if absent and moves the child process into `/sys/fs/cgroup/aardvark-dns/cgroup.procs` using async-signal-safe `libc` calls in `CommandExt::pre_exec`.

Verification log: `tests/services/containers/test_pods.py` (`The Pods' service ended`) verifies `aardvark-dns` survives after `orbyt-containers` exits and continues serving container DNS and pod restarts on both boards.

### nlbwmon: enable procd respawn on the accounting daemon

Patch: `patches/packages/0026-nlbwmon-respawn-the-daemon.patch`, for openwrt/packages.

Problem: `nlbwmon.init` omits `procd_set_param respawn`, leaving traffic accounting permanently inactive after an unexpected daemon exit until manual restart or reboot.

Why it matters here: Traffic accounting must resume automatically after process termination (`services/traffic-accounting`).

What the patch does: `start_service()` in `nlbwmon.init` adds `procd_set_param respawn`.

Verification log: `tests/services/traffic_accounting/test_counts.py` (`The daemon killed`) verifies `procd` respawns `nlbwmon` after `SIGKILL`, preserving prior totals and counting subsequent traffic.

### nlbwmon: define STOP=40 so shutdown flushes the database before read-only remount

Patch: `patches/packages/0027-nlbwmon-stop-the-daemon-while-its-database-can-be-wr.patch`, for openwrt/packages.

Problem: `nlbwmon` commits its in-memory counters to disk every `commit_interval` (24 h by default) and on clean shutdown. Because `nlbwmon.init` defines `START=60` with no `STOP`, `rcS` never stops `nlbwmon` before `K90 umount` remounts filesystems read-only; when PID 1 later sends `SIGTERM`, `nlbwmon`'s final database write fails on the read-only filesystem.

Why it matters here: Rebooting the router must preserve accumulated traffic-accounting data (`services/traffic-accounting`).

What the patch does: `nlbwmon.init` adds `STOP=40` so `K40nlbwmon` stops the daemon and flushes its database while storage is still writable.

Verification log: `tests/services/traffic_accounting/test_counts.py` (`After a restart of the router`) verifies recorded byte counts persist identically across a full router reboot on both boards.

### socat: initialize TUN ifreq address strictly as struct sockaddr_in

Patch: `patches/packages/0028-socat-keep-the-TUN-address-within-the-interface-requ.patch` (adds `net/socat/patches/100-tun-initialize-the-interface-address-as-an-IPv4-address.patch`), for socat, carried by openwrt/packages until upstreamed.

Problem: `xioopen_tun()` in `xio-tun.c` casts `&ifr.ifr_addr` (16 bytes, with only 24 bytes remaining in `struct ifreq` on 64-bit systems) to `union sockaddr_union *` and calls `socket_init(pf, ...)`. With `pf=ip6` (28 bytes), `pf=unix` or an unknown family, `socket_init` writes past the end of `ifr` on the stack (`-Warray-bounds`), even though the immediately following `SIOCSIFADDR` / `SIOCSIFNETMASK` ioctls always populate an IPv4 `struct sockaddr_in`.

Why it matters here: `socat` is built at `-O3` as an ACME dependency, and every compiler UB diagnostic is fixed at its root cause (`quality/undefined-behavior`).

What the patch does: `xio-tun.c` replaces `socket_init(pf, (union sockaddr_union *)&ifr.ifr_addr)` with `socket_in_init((struct sockaddr_in *)&ifr.ifr_addr)`.

Verification log: `socat` compiles at `-O3` with zero `-Warray-bounds` diagnostics.

### tailscale: bound tailscaled to CAP_NET_ADMIN, CAP_NET_BIND_SERVICE and CAP_NET_RAW

Patch: `patches/packages/0029-tailscale-run-tailscaled-with-a-VPN-s-capabilities-a.patch`, for openwrt/packages.

Problem: `tailscaled` runs as `root` with the full Linux capability bounding set, even though VPN operation requires only network administration (TUN/routes/rules/nftables), raw sockets and low-port binding (`kmod-tun` is already loaded as a package dependency).

Why it matters here: Network daemons run with least privilege and `no_new_privs` (`services/vpn`).

What the patch does: `net/tailscale/Makefile` installs `/etc/capabilities/tailscaled.json` granting only `CAP_NET_ADMIN`, `CAP_NET_BIND_SERVICE` and `CAP_NET_RAW`, and `tailscale.init` applies that capability set with `procd_set_param no_new_privs 1` via `procd_add_jail tailscaled`.

Verification log: `tests/services/vpn/test_tunnels.py` verifies `tailscaled` establishes VPN connectivity with bounded capabilities and `NoNewPrivs: 1` on both boards.

### tailscale: package the DERP relay server in tailscale-derper

Patch: `patches/packages/0030-tailscale-package-derper-in-tailscale-derper.patch`, for openwrt/packages.

Problem: OpenWrt's `net/tailscale` package compiles only `tailscale.com/cmd/tailscaled` from the Tailscale source archive and provides no binary package for `tailscale.com/cmd/derper`, so a router cannot host a DERP and STUN server of the same version as its `tailscaled`.

Why it matters here: Orbyt offers its tailnet a DERP and STUN server ([services.md](services.md)). `derper` verifies clients through `tailscaled`'s local API, which one source package keeps at one version on both sides, and runs under an account of its own.

What the patch does: `net/tailscale/Makefile` sets `GO_PKG:=tailscale.com` and `GO_PKG_BUILD_PKG:=$(GO_PKG)/cmd/tailscaled $(GO_PKG)/cmd/derper`, defines `Package/tailscale-derper` (`PROVIDES:=derper`, `DEPENDS:=$(GO_ARCH_DEPENDS) +ca-bundle`, `USERID:=derper:derper`) installing `/usr/sbin/derper`, and increments `PKG_RELEASE` to `3`.

Verification log: `tailscale` and `tailscale-derper` compile as PIE binaries from the one source archive on both boards, and `tests/services/vpn/test_relays.py` reaches `derper` over TLS and STUN from the internet while it runs as `derper`.

### bash: fix six undefined-behavior defects in bash 5.3

Patch: `patches/packages/0031-bash-fix-the-undefined-behavior-of-six-places.patch` (adds `100` through `105` under `utils/bash/patches/`), for GNU bash, carried by openwrt/packages until upstreamed.

Problem: Auditing `bash` 5.3 at `-O3` (`docs/undefined-behavior.md`) uncovered six undefined-behavior bugs:
- `100`: `make_command` zeroes `temp->value.Simple->flags` through a 24-byte `SIMPLE_COM *` even when `pointer` points to a 16-byte `GROUP_COM` or `SUBSHELL_COM` (`-Warray-bounds`).
- `101`: `parse_comsub` conditionally saves `local_extglob` when `shell_compatibility_level <= 51` and restores it using a re-evaluated check, reading uninitialized stack memory if parsing changed `BASH_COMPAT`.
- `102`: `array_value_internal` keeps a stale `SHELL_VAR *` across subscript evaluation that can unset, free or change the variable's array type (use-after-free and uninitialized index read).
- `103`: `split_at_delims` leaves output word counts uninitialized on strings containing only whitespace delimiters, feeding indeterminate values into `COMP_CWORD`.
- `104`: `do_redirection_internal` saves `wflags` only outside `posixly_correct` while restoring it whenever `posixly_correct` is set after word expansion.
- `105`: `pushd -N` computes `directory_list_offset - num` before bounds-checking `num`, overflowing signed `intmax_t` on `INTMAX_MIN`.

Why it matters here: `bash` ships in every image compiled at `-O3`, where compiler optimizations can exploit any undefined behavior (`quality/undefined-behavior`).

What the patches do: Add six atomic inner patches fixing each fault: clearing the leading `int` flags member directly (`100`), tracking `forced_extglob` explicitly (`101`), re-looking up the array variable after subscript expansion (`102`), initializing delimiter word counts (`103`), saving `wflags` unconditionally (`104`) and bounds-checking `num` before subtraction in `pushd` (`105`).

Verification log: `bash` 5.3 compiles at `-O3` with zero UB-indicative warnings in those functions, and regression tests verify subscript self-unset/retype, subshells, redirections and `pushd -9223372036854775808` without crashes or UBSan traps.

### catatonit: link as a static PIE when supported by the toolchain

Patch: `patches/packages/0032-catatonit-link-as-a-static-PIE.patch` (adds `utils/catatonit/patches/100-build-link-as-a-static-PIE-where-the-compiler-can.patch`), for openSUSE/catatonit, carried by openwrt/packages until upstreamed.

Problem: `catatonit` hardcodes `-all-static` in `Makefile.am`, producing a non-relocatable `ET_EXEC` binary at a fixed load address without ASLR, even on toolchains with `rcrt1.o` that support `-static-pie`.

Why it matters here: Every ELF executable in the image is audited for PIE/ASLR hardening (`firmware/toolchain`, `docs/optimization.md`).

What the patch does: `configure.ac` probes `-static-pie` with `AC_LINK_IFELSE` (falling back to `-all-static` if unsupported), and `utils/catatonit/Makefile` adds `-static-libgcc` to `TARGET_LDFLAGS` so OpenWrt's GCC links a self-contained static PIE without `libgcc_s`.

Verification log: `catatonit` links as a static `ET_DYN` PIE with zero dynamic library dependencies (`tests/firmware/test_toolchain.py`) and runs as Podman's container init on both boards.

### crun: update to 1.31

Patch: `patches/packages/0033-crun-update-to-1.31.patch`, for openwrt/packages.

Problem: The feed packages `crun` 1.28, which is vulnerable to `CVE-2026-115520` (CRIU external mount key host-path restore) and `CVE-2026-115521` (rootfs left writable via redirected read-only remount).

Why it matters here: `crun` is the OCI container runtime executing Podman workloads (`services/containers`).

What the patch does: `utils/crun/Makefile` updates `PKG_VERSION` to `1.31` and `LIBOCISPEC_COMMIT` to `65e2c08f43f3` (the submodule revision pinned by `crun` 1.31).

Verification log: `crun` 1.31 builds cleanly and passes all container and pod lifecycle tests on both boards (`tests/services/containers/test_pods.py`).

### crun: check json_gen_get_buf status in libcrun_container_update_from_values

Patch: `patches/packages/0034-crun-check-the-generated-JSON-before-using-it.patch` (adds `utils/crun/patches/100-update-check-the-generated-JSON-before-using-it.patch`), for containers/crun, carried by openwrt/packages until upstreamed.

Problem: `libcrun_container_update_from_values()` in `src/libcrun/container.c` ignores the return code of `json_gen_get_buf(gen, &buf, &buf_len)`. If allocation fails, `buf` and `buf_len` remain uninitialized and are passed directly to `libcrun_container_update()` (`-Wmaybe-uninitialized` at `-O3`).

Why it matters here: `crun` compiles at `-O3` and must not pass uninitialized pointers on allocation failure (`quality/undefined-behavior`).

What the patch does: `src/libcrun/container.c` checks `UNLIKELY (json_gen_get_buf (gen, &buf, &buf_len) != json_gen_status_ok)`, frees `gen` and returns `crun_make_error (err, 0, "json_gen_get_buf failed")`, matching `crun`'s other `json_gen_get_buf` callers.

Verification log: `crun` compiles at `-O3` without any `-Wmaybe-uninitialized` warning in `libcrun_container_update_from_values`.

### podman: update to 6.2.1

Patch: `patches/packages/0035-podman-update-to-6.2.1.patch`, for openwrt/packages.

Problem: The feed packages `podman` 6.1.2, which is affected by `CVE-2026-121885` (malicious image labels triggering unit restarts in auto-update), `CVE-2026-111361` (digest/signature verification bypass) and `CVE-2026-123876` (default seccomp socket rule bypass).

Why it matters here: `podman` runs declarative OCI pods on the router (`services/containers`).

What the patch does: `utils/podman/Makefile` updates `PKG_VERSION` to `6.2.1` and updates `PKG_HASH`.

Verification log: `podman` 6.2.1 builds cleanly with Go 1.27 and passes the `services/containers` suite on both boards.

### podman: pass -buildmode=pie through BUILDFLAGS when GO_PKG_ENABLE_PIE is set

Patch: `patches/packages/0036-podman-build-as-a-PIE-where-Go-packages-are.patch`, for openwrt/packages.

Problem: `podman` invokes `go build` through its own upstream `Makefile` rather than `GoPackage/Build/Compile`, omitting `-buildmode=pie` when `CONFIG_PKG_ASLR_PIE_ALL` is enabled. When `CONFIG_CCACHE` is also active, Go's linker probe runs only the first word of `CC` (`ccache`), fails to detect `-no-pie` support, and lets GCC's hardened PIE specs link non-PIC Go objects with text relocations that crash immediately with `SIGSEGV` under musl's dynamic loader.

Why it matters here: Orbyt builds with `CONFIG_PKG_ASLR_PIE_ALL=y` and `ccache`; `podman`, `quadlet` and `rootlessport` must link as valid PIE binaries (`firmware/toolchain`).

What the patch does: `utils/podman/Makefile` passes `BUILDFLAGS="$(if $(GO_PKG_ENABLE_PIE),-buildmode=pie)"` in `MAKE_VARS`.

Verification log: `podman`, `quadlet` and `rootlessport` build as clean relocatable PIE binaries without text relocations and execute cleanly under musl on both boards.

### podman: libpod: short-circuit ValidateDBConfig when recorded and configured paths are identical

Patch: `patches/packages/0037-podman-match-equal-database-paths-without-resolving-.patch` (adds `utils/podman/patches/020-libpod-match-equal-database-paths-without-resolving-them.patch`), for containers/podman, carried by openwrt/packages until upstreamed.

Problem: `ValidateDBConfig` in `libpod/sqlite_state.go` resolves symlinks on `dbVal` and `ourVal` in two separate filesystem calls, even when both strings are identical (`/var/run/containers/storage` where `/var/run` -> `/tmp/run`). Because `EvalSymlinks` resolves a path only once it exists on disk, a concurrent `podman` command creating `/tmp/run/containers/storage` between the two calls makes the same path string resolve differently and fail with `database configuration mismatch`.

Why it matters here: Concurrent `podman` invocations right after boot (before `/tmp/run/containers/storage` exists) otherwise fail intermittently (`services/containers`).

What the patch does: `checkField` in `libpod/sqlite_state.go` resolves symlinks only when `isPath && dbVal != ourVal`.

Verification log: `tests/services/containers/test_pods.py` (`podman-at-once.sh`) launches concurrent `podman` commands against a fresh `/tmp/run` with zero `database configuration mismatch` races.

### podman: storage/overlay: serialize home private-mount setup against lazy feature probes

Patch: `patches/packages/0038-podman-lock-overlay-s-home-mount-for-lazy-feature-pr.patch` (adds `utils/podman/patches/021-overlay-lock-home-s-mount-for-the-lazy-feature-probes.patch`), for containers/storage (`go.podman.io/storage`), carried by openwrt/packages until upstreamed.

Problem: The overlay storage driver holds the store's graph lock during `Init` (which bind-mounts `home` onto itself via `mount.MakePrivate`) and `Cleanup`, but does not hold it during lazy kernel feature probes (`getSupportsVolatile`, `getSupportsDataOnly`, `supportsIDmappedMounts`) triggered by `Status` or layer creation. When a concurrent `podman` process runs `Init`'s `mount.MakePrivate(home)` while a lazy probe has a temporary mount under `home`, the bind mount shadows the probe's mount path so its `Unmount` fails with `EINVAL`, leaking busy mounts that block unmounting `/mnt/data`.

Why it matters here: Concurrent `podman` commands on `/mnt/data/containers/storage` must never leak kernel mounts that prevent clean `/mnt/data` unmounts (`services/containers`, `storage/data-disk`).

What the patch does: `drivers/overlay/overlay.go` acquires a dedicated `home.lock` file in `runhome` around `mount.MakePrivate(home)` in `Init`, `mount.Unmount(d.home)` in `Cleanup`, and all three post-`Init` lazy feature probes.

Verification log: Concurrent `podman` invocations on a fresh `runhome` leak zero `compat*` overlay mounts and allow `/mnt/data` to unmount cleanly (`tests/services/containers/test_pods.py`).

## The luci series

### rpcd-mod-rrdns: pass actual remaining dname buffer capacity to snprintf

Patch: `patches/luci/0001-rpcd-mod-rrdns-give-snprintf-the-room-the-name-has-l.patch`, for openwrt/luci.

Problem: `rrdns_next_query()` writes 64 nibble labels into `char dname[73]` (advancing `p` by 64 bytes, leaving 9 bytes for `"ip6.arpa\0"`) and then calls `snprintf(p, p - dname - 1, "ip6.arpa")`, passing `63` as the buffer size when only `9` bytes remain. Under `_FORTIFY_SOURCE=3`, fortified `snprintf` detects `size > __bos(p)` and traps immediately, crashing `rpcd` on the first IPv6 reverse DNS lookup (such as `getHostHints`).

Why it matters here: Every package compiles at `_FORTIFY_SOURCE=3`, and LuCI pages query `getHostHints` on networks with IPv6 hosts (`firmware/web-pages`).

What the patch does: `rrdns.c` passes `sizeof(dname) - (p - dname)` to `snprintf()`.

Verification log: `rpcd` performs IPv6 reverse DNS lookups (`rrdns` / `getHostHints`) without fortification traps on both boards.

### luci-base: compile host po2lmo and jsmin inside HOST_BUILD_DIR

Patch: `patches/luci/0002-luci-base-build-po2lmo-and-jsmin-in-the-host-build-d.patch`, for openwrt/luci.

Problem: `Host/Compile` and `Host/Install` in `modules/luci-base/Makefile` build `po2lmo` and `jsmin` in-place inside the feed's `src/` directory rather than `$(HOST_BUILD_DIR)` (where `Host/Prepare` already copies `src/`). Writing build artifacts into `src/` advances timestamps inside the package source directory after `.prepared`, forcing `luci-base` (host and target) to re-prepare and rebuild on every incremental `make`.

Why it matters here: Incremental firmware builds must not needlessly rebuild `luci-base` (`build/boards`).

What the patch does: `Host/Compile` runs `$(MAKE) -C $(HOST_BUILD_DIR) clean po2lmo jsmin` and `Host/Install` installs both binaries from `$(HOST_BUILD_DIR)`.

Verification log: `modules/luci-base/src/` stays clean across builds and incremental `make` runs skip `luci-base` when unchanged.

### luci-base: lmo: cast signed byte to uint32_t before left-shifting in sfh_hash

Patch: `patches/luci/0003-luci-base-hash-without-shifting-a-negative-value.patch`, for openwrt/luci.

Problem: `sfh_hash()` in `modules/luci-base/src/lib/lmo.c` evaluates `(signed char)data[sizeof(uint16_t)] << 18`. For any byte `>= 0x80` (ubiquitous in multi-byte UTF-8 strings), left-shifting a negative signed integer is undefined behavior in C and traps under UBSan, breaking LuCI pages rendered in Simplified Chinese.

Why it matters here: LuCI supports Simplified Chinese translations (`firmware/web-pages`, `firmware/web-theme`) and must execute cleanly in the `ubsan` profile (`docs/undefined-behavior.md`).

What the patch does: `lmo.c` casts `(signed char)data[sizeof(uint16_t)]` to `uint32_t` before `<< 18`, preserving the two's-complement bit pattern expected by existing `.lmo` catalogs without signed left-shift UB.

Verification log: Rendering LuCI pages in Simplified Chinese executes with zero UBSan traps and matches all `.lmo` translation hashes on both boards.

### luci-base: end a process's owner at the first space

Patch: `patches/luci/0004-luci-base-a-process-s-owner-is-one-word.patch`, for openwrt/luci.

Problem: `process_list()` in `luci-base`'s `ucode/sys.uc` reads the owner from a line of `top` with a greedy `(.+)`. A command line that ends like the columns of `top` moves the end of that group, so the owner becomes the true columns plus most of the command line, and the PID's state, sizes and command are the ones the process made up.

Why it matters here: Containers choose their own command lines (`firmware/web-pages`), and the Processes page must show the process that runs, not one it claims to be.

What the patch does: Replaces the group with `([^ ]+)`, as an account's name has no space.

Verification log: `tests/firmware/test_web_pages.py` runs a process whose command line forges a second set of columns and reads its true owner, state and command from the page.

### luci-mod-status: insert a process's owner as text

Patch: `patches/luci/0006-luci-mod-status-show-a-process-s-owner-as-text.patch`, for openwrt/luci.

Problem: `view/status/processes.js` hands the owner to `cbi_update_table()` as a string, which inserts it as HTML. Upstream's fix for the command column (backported as 0005) left the owner, which comes out of the same line of `top`.

Why it matters here: A script in the page runs with the administrator's session (`firmware/web-pages`).

What the patch does: Puts the owner in a `span` of its own as a text child, as the command already is.

Verification log: `tests/firmware/test_web_pages.py` opens the page in a browser with a process whose command line holds markup in both columns and finds no element made from it.

### luci-mod-status: luci-bwc: read record timestamps via memcpy without 8-byte alignment assumptions

Patch: `patches/luci/0007-luci-mod-status-read-a-record-s-time-without-alignme.patch`, for openwrt/luci.

Problem: `timeof(void *entry)` in `luci-bwc.c` casts every mmap'd record pointer to `struct traffic_entry *` (8-byte aligned due to `uint64_t` fields) to read its leading 32-bit `time` field. Because `struct load_entry` is 12 bytes, odd-indexed load records lie at 4-byte-aligned addresses (`offset % 8 == 4`), causing misaligned pointer dereference traps under UBSan and leaving load graphs empty.

Why it matters here: LuCI's realtime load status page must work cleanly in `ubsan` builds (`docs/undefined-behavior.md`).

What the patch does: `timeof(const void *entry)` copies the leading `uint32_t` timestamp via `memcpy(&time, entry, sizeof(time))` before `be32toh(time)`.

Verification log: `luci-bwc` records and serves load, traffic and connection histories with zero UBSan traps on both boards.

### luci-mod-status: tag overview cards with data-include and derive fallback titles from include names

Patch: `patches/luci/0008-luci-mod-status-name-the-overview-s-sections.patch`, for openwrt/luci.

Problem: `view/status/index.js` renders every status include inside an unlabelled `<div class="cbi-section">`, giving themes no semantic selector to arrange specific cards, and its fallback title regex expects legacy `[ViewStatusInclude...]` class strings whereas LuCI's class loader now numbers classes as `[Anonymous46Class]`.

Why it matters here: Themes need deterministic `data-include` attributes on overview sections, and untitled includes must never render `[Anonymous..Class]` headings (`firmware/web-theme`).

What the patch does: `view/status/index.js` attaches `include.name` (the include filename stripped of its numeric `NN_` sort prefix and `.js` suffix), sets `data-include` on each `.cbi-section`, and derives fallback titles directly from `include.name`.

Verification log: Status overview sections carry `data-include="system"`, `"network"`, `"storage"`, etc., verified by `tests/firmware/test_web_theme.py`.

### luci-mod-status: omit virtual/stacked mounts and deduplicate block devices in storage overview

Patch: `patches/luci/0009-luci-mod-status-list-each-filesystem-once.patch`, for openwrt/luci.

Problem: The Status -> Overview storage card excludes only five hardcoded mount paths, so running Podman containers floods the overview with per-container `tmpfs`, `ramfs`, `overlay` and bind mounts (listing the same underlying `/mnt/data` block device repeatedly under long container storage paths), plus `/rom/overlay`.

Why it matters here: Running OCI pods on `/mnt/data` must keep the Status -> Overview storage card concise and accurate (`firmware/web-pages`, `services/containers`).

What the patch does: `getMountPoints` in `modules/luci-base/root/usr/share/rpcd/ucode/luci` includes `fstype` in each mount entry, and `25_storage.js` skips `/rom/overlay`, `overlay`/`ramfs`/`tmpfs` virtual filesystems, and duplicate mount entries for an already-listed block `device`.

Verification log: With active Podman pods, Status -> Overview displays Disk space, Temp space and `/mnt/data`'s block device once without container overlay clutter.

### luci-mod-status: render firmware and LuCI versions with ui.itemlist

Patch: `patches/luci/0010-luci-mod-status-keep-each-version-whole.patch`, for openwrt/luci.

Problem: `10_system.js` concatenates `boardinfo.release.description` and `luciversion` into a single string separated by `' / '`, causing narrow viewports to wrap lines mid-version token instead of breaking cleanly at the separator.

Why it matters here: Narrow mobile viewports must wrap version pairs cleanly between the firmware release and LuCI version (`firmware/web-theme`).

What the patch does: `10_system.js` renders the Firmware Version cell via `ui.itemlist(E([]), [ null, boardinfo.release?.description, null, luciversion ], ' / ')`.

Verification log: Narrow viewports keep each version string intact and break at the `' / '` itemlist separator (`tests/firmware/test_web_theme.py`).

### luci-app-cloudflared: display cloudflared logs from syslog via views.LogreadBox

Patch: `patches/luci/0011-luci-app-cloudflared-show-the-system-log-s-lines.patch`, for openwrt/luci.

Problem: `view/cloudflared/log.js` polls `/var/log/cloudflared.log` via `fs.read()` and expects JSON log lines. Without a `logfile` configured it shows an error notification on every poll, and with a `logfile` configured `cloudflared` never rotates the file so it eventually exceeds `rpcd`'s file-read size limit and breaks the page.

Why it matters here: `cloudflared` logs to syslog by default (`services/cloudflare-tunnel`), so its LuCI log tab must read from syslog reliably.

What the patch does: `view/cloudflared/log.js` uses `views.LogreadBox('cloudflared', _('Log'))` (matching `luci-app-acme`), and `luci-app-cloudflared.json` grants `ubus` `log: [ "read" ]` in place of `/var/log/cloudflared.log`.

Verification log: LuCI's Cloudflare Tunnel log view displays `cloudflared` syslog entries cleanly without `/var/log/cloudflared.log`.

### luci-app-qosify: render interface and class attributes with ui.itemlist

Patch: `patches/luci/0013-luci-app-qosify-list-a-device-s-facts-as-pairs.patch`, for openwrt/luci.

Problem: `luci-app-qosify` formats shaped interface status and class DSCP values as comma-joined prose strings (`"device: %s, ingress: %s, egress: %s"`), which wrap mid-pair (and mid-word in Chinese) in narrow table cells.

Why it matters here: Status cards and tables must keep label-value pairs together across responsive breakpoints and Chinese localization (`firmware/web-theme`, `docs/conventions.md`).

What the patch does: `view/qosify/main.js` and `view/status/include/75_qosify.js` render status badges and `Device` / `Ingress` / `Egress` pairs with `ui.itemlist()`, matching LuCI's network interface views.

Verification log: QoS overview and app tables wrap cleanly between `ui.itemlist` pairs on narrow screens in both English and Simplified Chinese.

### luci-app-upnp: delete port-mapping leases by protocol and external port

Patch: `patches/luci/0016-luci-app-upnp-delete-a-mapping-by-its-protocol-and-p.patch`, for openwrt/luci.

Problem: `luci-app-upnp` identifies a mapping to delete by its 1-based position in the active firewall rules list, and `delete_rule` in `luci.upnp` deletes that line number from `miniupnpd`'s lease file. Firewall rule order and lease-file line order match only until a mapping is renewed: renewal leaves the firewall rule in place while moving its lease line to the end of `upnp.leases`, so deleting one mapping removes a different mapping instead.

Why it matters here: LuCI's UPnP page and overview card must delete the exact mapping requested (`network/port-mapping`).

What the patch does: `luci.upnp` identifies each rule by a `<PROTO>:<extport>` token (`^(TCP|UDP):[0-9]+$`) and deletes the matching `^<PROTO>:<extport>:` line from `upnp_lease_file` in `delete_rule`, with `upnp.js` and `80_upnp.js` passing `rule.token` instead of a positional rule index.

Verification log: `tests/network/test_port_mapping.py` verifies LuCI deletes the targeted mapping accurately even after lease renewals reorder `upnp.leases`.

## QEMU

### qemu: hw/sd/sdhci-pci: include PCIDevice configuration space in VMState

Patch: `patches/qemu/0001-hw-sd-sdhci-pci-migrate-the-PCI-device-state.patch`, for QEMU (`nix/qemu.nix`).

Problem: `sdhci-pci` reuses `sdhci_vmstate`, which serializes only SDHCI controller registers and omits `VMSTATE_PCI_DEVICE`. Across `savevm`/`loadvm` or live migration, PCI configuration space and BAR mappings are lost: every SDHCI register reads as `0xffffffff` and the guest kernel loses its root/boot SD card (`Controller never released inhibit bit(s)`).

Why it matters here: Emulated NanoPi R6S system tests boot from `sdhci-pci` and restore VM snapshots via `loadvm` across test cases (`testing/emulation`).

What the patch does: `hw/sd/sdhci-pci.c` defines `sdhci_pci_vmstate` saving `VMSTATE_PCI_DEVICE(pcidev, SDHCIState)` followed by `sdhci_vmstate` as a `VMS_STRUCT` subsection and assigns `dc->vmsd = &sdhci_pci_vmstate` in `sdhci_pci_class_init`.

Verification log: Emulated R6S VMs survive `savevm`/`loadvm` snapshot restores with `sdhci-pci` BARs mapped and eMMC/SD I/O intact across all system test suites.

## Pebble

### pebble: wfe: disable authorization reuse completely when PEBBLE_AUTHZREUSE=0

Patch: `patches/pebble/0001-wfe-reuse-no-authorization-at-PEBBLE_AUTHZREUSE-0.patch`, for letsencrypt/pebble (`nix/pebble.nix`).

Problem: `makeAuthorizations()` creates a fresh pending authorization instead of reusing an existing valid authorization only when `rand.Intn(100) > wfe.authzReusePercent`. Because `rand.Intn(100)` returns `0..99`, `0 > 0` is false 1% of the time when `PEBBLE_AUTHZREUSE=0`, silently reusing a prior authorization and skipping DNS-01/HTTP-01 challenges in 1 of 100 test runs.

Why it matters here: Certificate tests run Pebble with `PEBBLE_AUTHZREUSE=0` and wait for every issuance order to perform its DNS-01 challenge (`services/certificates`).

What the patch does: `wfe/wfe.go` compares `rand.Intn(100) >= wfe.authzReusePercent`, reusing 0% of authorizations at `0` and 100% at `100`.

Verification log: With `PEBBLE_AUTHZREUSE=0`, 100% of orders create fresh pending authorizations requiring challenge validation.

## Feed packages

### einat: feat: mark inbound packets translated back to internal hosts

Patch: `feed/net/einat/patches/100-mark-inbound-packets-translated-back.patch`, for eh5/einat-ebpf.

Problem: Because `einat` performs endpoint-independent SNAT/DNAT in `tcx` ingress before netfilter `conntrack` sees the packet, translated inbound packets reach `fw4`'s forward chain looking like unsolicited WAN-to-LAN traffic unless marked.

Why it matters here: `fw4` must accept inbound packets reverse-translated by `einat` while still blocking unsolicited WAN traffic (`network/nat`, `config/marks.tsv`).

What the patch does: Adds `inbound_mark` (`--inbound-mark` CLI flag and `config.sample.toml` setting, defaulting to `0`), ORing the configured mark into `skb->mark` inside `ingress_rev_snat` whenever an inbound packet matches an active NAT binding and is translated back to an internal host.

Verification log: `tests/network/test_nat.py` verifies endpoint-independent full-cone inbound reachability for marked reverse-NAT traffic while unmapped inbound WAN packets are dropped.

### einat: fix: exit on fatal eBPF load or attach errors on present interfaces

Patch: `feed/net/einat/patches/200-end-when-an-interface-cannot-be-configured.patch`, for eh5/einat-ebpf.

Problem: `IfContext::reconfigure` logs eBPF program load, attach or map-configuration errors and keeps the daemon running idle (and panics via `.unwrap()` on netlink query errors), leaving `procd` convinced the service is healthy while WAN traffic bypasses NAT.

Why it matters here: `procd` supervision and health checks rely on `einat` exiting when it fails to configure an active WAN interface so `procd` respawns it (`network/nat`).

What the patch does: `src/main.rs` propagates netlink query errors with `?` and terminates the daemon on `attach()` failure unless the target interface disappeared, went down or changed `ifindex` concurrently during configuration.

Verification log: `einat` exits cleanly for `procd` respawn on BPF attachment errors while riding through transient `pppoe-wan` link disappearances cleanly.

### honk: build(ebpf): support building eBPF objects with a distribution Rust toolchain

Patch: `feed/net/honk/patches/001-build-ebpf-build-the-objects-with-a-distribution-s-Rust.patch`, for daeuniverse/honk.

Problem: `ci/ebpf-objects.sh` invokes `rustup`'s `cargo +<nightly>` pinned in `crates/honk-ebpf/rust-toolchain.toml` and embeds that nightly toolchain string in bundle receipts checked by `honk-core`'s `build.rs`, preventing offline distribution builds using OpenWrt's host `rustc`/`cargo`.

Why it matters here: `feed/net/honk` compiles `honk`'s eBPF programs from source using OpenWrt's pinned Rust toolchain without `rustup` or network access (`build/upstream-pinning`).

What the patch does: `ci/ebpf-objects.sh` and `honk-core` honor `HONK_EBPF_TOOLCHAIN`, using `cargo` and `rustc` from `PATH` with `--locked` (requiring `RUSTC_BOOTSTRAP=1` only for `-Zbuild-std`) and recording that toolchain identifier in the bundle receipts; default `rustup` builds without `HONK_EBPF_TOOLCHAIN` are unchanged.

Verification log: `feed/net/honk` builds all eBPF objects and `honk-core` reproducibly from locked vendor sources under OpenWrt's Rust toolchain.

### honk: build(outbound): replace Once::default() with OnceLock<()> for Rust 1.99 compatibility

Patch: `feed/net/honk/patches/002-build-outbound-build-with-Rust-1.99.patch`, for daeuniverse/honk.

Problem: `shadowsocks/gro.rs` derives `Default` on a struct containing `std::sync::Once`, which implements `Default` only starting in Rust 1.100, breaking builds on Rust 1.99 for a single one-time socket buffer tuning flag.

Why it matters here: The workspace and toolchain support Rust 1.99 (`docs/conventions.md`).

What the patch does: `gro.rs` replaces `Once` (`call_once`) with `OnceLock<()>` (`get_or_init`), which has implemented `Default` since stabilization and executes the socket-tuning closure once identically.

Verification log: `honk-outbound` compiles cleanly on Rust 1.99 and newer.

### honk: feat(cli): add offline `honk-core check` configuration admission subcommand

Patch: `feed/net/honk/patches/003-feat-cli-add-check-offline-admission-of-a-configuration.patch`, for daeuniverse/honk.

Problem: `honk-core` validates configuration only when starting (which binds listeners, attaches BPF programs and contends for the running instance lock) or on `SIGHUP` reload (which retains the previous configuration on error and logs diagnostics without returning an exit status). Staging tools have no offline CLI command to check whether `honk-core` will admit a `.dae` configuration.

Why it matters here: `orbyt-proxy` and `config-push` validate rendered `.dae` configurations offline before activating or reloading `honk` (`network/proxy-engine`, `ops/config-push`).

What the patch does: Adds `honk-core -c <config> check` (`honk-core`'s `src/check.rs` and `offline::validate_for_start` under the `native-api` feature, rejecting `--store db` and non-`.dae` files) to parse the `.dae` entry and its includes, validate outbound/group definitions, and compile routing and DNS rules against geodata from the configured `data_dir` without binding sockets, creating files or attaching programs—printing findings on stderr without secret values and reporting missing `geosite.dat`/`geoip.dat` files as `warning[geo-asset-missing]`.

Verification log: `honk-core -c <config> check` admits valid rendered `.dae` configurations (including before geodata files exist, with `warning[geo-asset-missing]`) and rejects malformed syntax, unknown routing targets or out-of-directory includes with a non-zero exit status (`tests/network/proxy_engine/test_model.py`).

### honk: fix(daens): share `/var/run/netns` without hiding or unmounting sibling namespaces

Patch: `feed/net/honk/patches/004-fix-daens-keep-the-namespace-registry-as-other-tools-share-it.patch`, for daeuniverse/honk.

Problem: When `/var/run/netns` is not yet a mountpoint, `create_daens_namespace()` mounts a fresh `tmpfs` over `/var/run/netns` at startup (hiding any network namespaces registered beforehand) and `cleanup_dae0_interface()` detaches that `tmpfs` on teardown—removing every network namespace registered in `/var/run/netns` while `honk` was running, including Podman/netavark container namespaces.

Why it matters here: `honk` and Podman containers run concurrently on the router and share `/var/run/netns` (`network/transparent-proxy`, `services/containers`).

What the patch does: `honk-core`'s `src/daens.rs` replaces the parent `tmpfs` mount and teardown unmount with `share_netns_registry("/var/run/netns")`, applying `MS_SHARED | MS_REC` (after a one-time recursive self-bind `MS_BIND | MS_REC` when `EINVAL` indicates `/var/run/netns` is not yet a mountpoint, matching `iproute2` and `podman`) and removing only `/var/run/netns/daens` on cleanup.

Verification log: Starting, stopping and restarting `honk` preserves network namespaces registered in `/var/run/netns` both before startup and while `honk` runs (`the_netns_registry_keeps_other_tools_namespaces` and `tests/services/containers/test_proxy.py`).

### honk: fix(nfqueue): ignore async `NLMSG_ERROR` `-ENOENT` replies for dropped packets

Patch: `feed/net/honk/patches/005-fix-nfqueue-a-verdict-for-a-packet-no-longer-queued-ends-nothing.patch`, for daeuniverse/honk.

Problem: `honk-nfqueue` sends `NFQNL_MSG_VERDICT` messages without `NLM_F_ACK` on the queue netlink socket, so the kernel emits an asynchronous `NLMSG_ERROR` reply on that socket only when a verdict fails—including `-ENOENT` when the kernel already flushed the queued packet on interface link-down or netfilter hook unregistration during firewall table reloads. Because `dispatch_datagram()` treated every non-`NFQA_MSG_PACKET` netlink message as a fatal protocol error (`unexpected netfilter netlink message type 2`), any raced packet drop terminated the `nfqueue` listener.

Why it matters here: WAN link transitions and `fw4` reloads flush kernel queues routinely and must never terminate `honk`'s `nfqueue` listener (`network/transparent-proxy`).

What the patch does: `dispatch_datagram()` in `honk-nfqueue`'s `src/queue.rs` passes `NLMSG_ERROR` frames to `verdict_answer()`, ignoring `-ENOENT` replies to `NFQNL_MSG_VERDICT` while failing on any other verdict errno with `FatalError::VerdictRefused` and on non-verdict `NLMSG_ERROR` frames with `FatalError::UnexpectedMessage`.

Verification log: Unit and isolated-netns kernel tests in `honk-nfqueue` plus `tests/network/transparent_proxy/test_honk.py` verify the `nfqueue` listener continues serving across interface link-downs and `fw4` reloads.

### honk: fix(nfqueue): leave excess token cleanups to kernel staging expiry instead of aborting

Patch: `feed/net/honk/patches/006-fix-nfqueue-leave-token-cleanups-past-the-bound-to-the-janitor.patch`, for daeuniverse/honk.

Problem: `PendingUdpVerdicts::schedule_cleanup()` in `honk-core`'s `src/control/nfqueue/watchdog.rs` caps `scheduled_cleanups` at `MAX_SCHEDULED_CLEANUPS` (`4,096`) and signals a process-fatal error (`scheduled cleanup set reached NFQUEUE maxlen`) when full. Because shed UDP packets release immediately while their `CleanupRequest::Token` retirements drain asynchronously in batches, sustained UDP flow shedding faster than batch retirement fills the set and terminates `honk`.

Why it matters here: High-rate bursts of short-lived UDP flows on CPU-constrained routers must degrade gracefully rather than aborting the proxy daemon (`network/transparent-proxy`).

What the patch does: When `scheduled_cleanups.len() >= MAX_SCHEDULED_CLEANUPS`, `schedule_cleanup()` skips inserting additional `CleanupRequest::Token` entries, increments `cleanup_full` (`cleanupFull` in Clash API NFQUEUE metrics), and leaves those fenced kernel staging entries to their 120-second expiry and background janitor, while `CleanupRequest::Flow` (bounded by the 4,096 correlator cells) always inserts.

Verification log: `a_full_cleanup_set_leaves_token_cleanups_to_the_janitor` and `tests/network/transparent_proxy/test_honk.py` verify excess token cleanups increment `cleanupFull` without triggering a fatal shutdown while flow cleanups continue scheduling.

### honk: fix(ebpf): return `TC_ACT_UNSPEC` on WAN egress pass-through to continue the `tcx` chain

Patch: `feed/net/honk/patches/007-fix-ebpf-a-WAN-egress-pass-continues-the-tcx-chain.patch`, for daeuniverse/honk.

Problem: In `honk-ebpf`'s `src/egress.rs`, `wan_egress` (which runs after route lookup on host-originated WAN packets) returned `TC_ACT_OK` (`0`, `TCX_PASS`) on direct verdicts and on packets matching `dae_socket_mark` or `CLASSIFIED_MARK`. In `tcx`, `TC_ACT_OK` terminates the chain, preventing any subsequent `tcx` egress link or `clsact` filter—such as `qosify`'s egress DSCP classifier whenever `qosify` attached after `honk`—from seeing host direct traffic or `honk`'s own outbound node connections.

Why it matters here: On WAN egress, `einat`, `honk` and `qosify` share `tcx` across independent service restarts and PPPoE redials, and passed packets must always continue through the chain to `qosify` (`network/tc-hook-order`, `network/qos`).

What the patch does: `do_tproxy_wan_egress`, `do_tproxy_wan_egress_tcp` and `fast_path_decision` in `honk-ebpf`'s `src/egress.rs` return `TC_ACT_UNSPEC` (`-1`, `TCX_NEXT`) after writing the direct mark or matching the `dae_socket_mark` / `CLASSIFIED_MARK` bypass guards on WAN egress, while pre-routing `lan_ingress` mark-bearing passes keep returning `TC_ACT_OK`.

Verification log: `honk`'s `tcx` routing tests and `tests/network/test_tc_hook_order.py` verify WAN egress direct and proxy-socket traffic reaches `qosify` for DSCP classification regardless of relative `honk` and `qosify` attachment order on both boards.

### honk: fix(sysctl): preserve WAN `accept_ra` when explicitly set to `0`

Patch: `feed/net/honk/patches/008-fix-sysctl-leave-a-WAN-s-accept_ra-of-0-alone.patch`, for daeuniverse/honk.

Problem: Because `honk` pins `net.ipv6.conf.all.forwarding=1`, `enable_wan_accept_ra()` writes `net.ipv6.conf.<wan>.accept_ra=2` unconditionally on every WAN root interface—overwriting `accept_ra=0` where `netifd` deliberately disabled kernel RA processing so `odhcp6c` handles IPv6 addresses and default routes in user space.

Why it matters here: OpenWrt sets `accept_ra=0` on WAN interfaces managed by `odhcp6c`; raising it to `2` causes the kernel to install conflicting autoconf addresses and default routes alongside `netifd` (`network/wan`, `network/transparent-proxy`).

What the patch does: `raises_accept_ra()` in `honk-core`'s `src/sysctl.rs` evaluates `current.is_none_or(|value| value.trim() != "0")`, so `enable_wan_accept_ra()` leaves `accept_ra` untouched when its current value is `"0"` and writes `"2"` whenever it is any non-`"0"` value or cannot be read.

Verification log: `accept_ra_of_zero_is_left_alone` and `tests/network/transparent_proxy/test_honk.py` confirm `accept_ra=0` stays intact on `pppoe-wan` / WAN interfaces while non-zero values are raised to `2`.

### honk: fix(pool): drop pooled connections bound to lost local addresses on network changes

Patch: `feed/net/honk/patches/009-fix-pool-drop-connections-from-an-address-the-host-lost.patch`, for daeuniverse/honk.

Problem: Idle `Bare` and `Ready` streams in `ConnectionPool` stay bound to the local source IP address from which they were dialed. After a WAN PPPoE redial or DHCP renewal assigns a new local IP, those sockets report neither an error nor peer EOF, so pre-reuse liveness probes keep them and reused connections stall retransmitting from an unroutable source address until timeout.

Why it matters here: Outbound proxy traffic must recover immediately after WAN PPPoE redials assign a new IPv4 or IPv6 address (`network/transparent-proxy`, `network/wan`).

What the patch does: On `ControlCommand::NetworkChanged` (`honk-core`'s `src/control/runtime.rs`), `honk` queries active local interface addresses via `pool::host_addresses()` (`getifaddrs`) and invokes `ConnectionPool::drop_unowned(&owned)` (`src/pool.rs`), evicting every `Bare` and `Ready` pooled stream whose `getsockname` IP is no longer assigned to the host (keeping streams when `getifaddrs` or `getsockname` cannot be read).

Verification log: `drop_unowned_drops_the_streams_of_a_lost_address` and `tests/network/transparent_proxy/test_honk.py` verify immediate eviction of stale-source pooled connections and seamless outbound proxy connectivity across WAN PPPoE redials.

### honk: fix(deps): update `serde_json` to `1.0.157` for `RUSTSEC-2026-0650`

Patch: `feed/net/honk/patches/010-fix-deps-update-serde_json-to-1.0.157.patch`, for daeuniverse/honk.

Problem: In `serde_json` before `1.0.157`, enabling the `raw_value` feature (activated transitively by `axum` in `honk`'s workspace) allows `$serde_json::private::RawValue` payloads nested inside `serde_json::Value` to bypass `serde_json`'s recursion depth limit (`RUSTSEC-2026-0650`). Because `honk` parses `vmess://` share-link JSON fields into `Value`, a single 51 KB crafted `vmess://` link in a subscription or `node` block overflows a worker thread's stack and aborts `honk`.

Why it matters here: `honk` parses remote subscription feeds and share links (`network/proxy-engine`, `docs/supply-chain/honk.md`) and must reject adversarial `vmess://` payloads without stack-overflow crashes.

What the patch does: Updates `serde_json` from `1.0.154` to `1.0.157` in `Cargo.lock` (resolving `RUSTSEC-2026-0650`, `RUSTSEC-2026-0649` and `RUSTSEC-2026-0659`) and adds regression test `vmess_link_of_nested_raw_values_costs_only_its_node` in `honk-core`'s `src/subscription/tests.rs`.

Verification log: `vmess_link_of_nested_raw_values_costs_only_its_node` verifies that a 50-layer nested `RawValue` `vmess://` link is dropped cleanly while valid sibling subscription nodes load without stack overflow.

### honk: fix(config): drop duplicate-ID `.dae` node entries with a warning instead of rejecting the config

Patch: `feed/net/honk/patches/011-fix-config-keep-the-first-of-node-entries-that-dial-alike.patch`, for daeuniverse/honk.

Problem: `honk` derives each node's identity (`node.id`) from its dial parameters and deterministically rejects the entire configuration with `error[duplicate-node-id]` whenever two entries dial identically—even when a subscription lists the same server twice under different display names or overlaps an explicit operator-defined node.

Why it matters here: `orbyt-proxy` emits explicit operator-defined nodes ahead of subscription nodes in `.dae` `node {}` blocks and references explicit nodes by name in groups and chains (`network/proxy-engine`); duplicate dial targets must neither abort configuration loading nor override earlier explicit nodes.

What the patch does: `parse_node_entry()` in `honk-config`'s `src/parser/entries.rs` drops any `.dae` `node {}` entry whose derived `node.id` matches an earlier entry in `nodes`, emitting `warning[duplicate-node-entry]` and keeping the first entry (while still running `on_entry` beforehand for source-span checks and preserving duplicate-ID rejection elsewhere).

Verification log: `startup_load_keeps_the_first_of_entries_that_dial_alike` and `tests/network/proxy_engine/test_model.py` confirm `.dae` configurations with duplicate dial endpoints load cleanly, retain the first entry, and emit `duplicate-node-entry`.

### honk: fix(ebpf): leave LAN TCP connections to the host's own addresses to the kernel

Patch: `feed/net/honk/patches/012-fix-ebpf-leave-a-TCP-connection-to-the-host-to-the-host.patch`, for daeuniverse/honk.

Problem: LAN ingress redirects a new TCP connection to any address of the host, its WAN address included, to the control plane unless a rule by address sends it `direct(must)`. A rule by name then matches a name the client chose, and `direct` opens the connection anew from the host: the service sees the host's own address, and the firewall's input rules for the client's interface never run.

Why it matters here: Containers and VPN peers must not reach the router's SSH and LuCI (`services/containers`, `services/vpn`), whatever the order of the user's rules; the WAN address changes with every PPPoE dial, so no rule in the configuration can name it.

What the patch does: `do_tproxy_lan_ingress()` in `honk-ebpf`'s `src/ingress.rs` looks up the route of a pure SYN to a port other than 53, and passes it to the kernel when the destination is host-local, as it already does for UDP that matches a wildcard socket. The reference and design documents say so in all three languages.

Verification log: On Linux 7.4 in QEMU, a container that asks the WAN address for a name a `direct` rule allows gets the router's web server before the patch, which sees the router's address, and is refused by the firewall after it; `tests/services/containers/test_proxy.py` repeats it on both boards with both backends.

### sing-box: dns: return SERVFAIL to clients when an upstream DNS exchange fails

Patch: `feed/net/sing-box/patches/001-dns-Answer-a-failed-exchange-with-SERVFAIL.patch`, for SagerNet/sing-box.

Problem: When an upstream DNS transport exchange fails in `Router.finishExchangeAsync`, `sing-box` invokes `callback(nil, err)`, sending no DNS response over UDP and closing the connection over TCP. Downstream forwarders such as `dnsmasq` must then wait out their full multi-second query timeout instead of failing over immediately.

Why it matters here: `dnsmasq` forwards queries through `sing-box` first (`network/dns`); returning `SERVFAIL` immediately lets `dnsmasq` fail over or report failure without multi-second client stalls.

What the patch does: `dns/router.go` answers failed exchanges (other than explicit `R.ErrDrop` rule drops, which remain silent) with `FixedResponseStatus(message, mDNS.RcodeServerFailure)`, accompanied by Go unit tests in `dns/router_exchange_test.go`.

Verification log: `dns/router_exchange_test.go` and `tests/network/transparent_proxy/test_sing_box.py` verify immediate `SERVFAIL` responses on upstream transport errors while drop rules remain silent.

### sing-box: rule-set: retry failed remote rule-set fetches after one minute and bound clock-skew delays

Patch: `feed/net/sing-box/patches/002-rule-set-Retry-a-failed-update-within-a-minute.patch`, for SagerNet/sing-box.

Problem: `sing-box`'s remote rule-set updater treats a failed HTTP download identically to a successful refresh, waiting the full `update_interval` (24 h by default) before retrying—leaving rule-sets seeded from an empty `initial_path` before WAN link-up empty for an entire day. In addition, comparing cached `lastUpdated` timestamps against an unsynchronized boot clock can delay updates arbitrarily beyond `update_interval`.

Why it matters here: `sing-box` starts at boot from empty initial `.srs` files before PPPoE WAN and NTP finish (`network/transparent-proxy`), so failed boot-time rule-set fetches must retry promptly once WAN comes up.

What the patch does: `route/rule/rule_set_remote.go` and `rule_set_updater.go` schedule a 1-minute retry after any failed fetch and clamp positive clock-skew intervals to at most one `update_interval`, with unit tests in `rule_set_updater_test.go`.

Verification log: `rule_set_updater_test.go` and `tests/network/transparent_proxy/test_sing_box.py` verify remote rule-sets recover within a minute after initial boot/network unavailability.

## Prepared for upstream

### build: make EROFS rootfs compression selectable between lz4hc and lzma

Patch: `docs/upstream/0001-build-make-the-EROFS-compression-selectable.patch`, prepared for openwrt/openwrt (not carried in `patches/openwrt`).

Problem: `include/image.mk` tests `ifeq ($(CONFIG_EROFS_FS_ZIP_LZMA),y)` to select LZMA compression for `mkfs.erofs`, but that Kconfig symbol does not exist—the kernel symbol is `CONFIG_KERNEL_EROFS_FS_ZIP_LZMA`, which has no prompt and defaults to `y` whenever EROFS is enabled. Consequently the LZMA branch is dead code and every EROFS rootfs uses `lz4hc,12`, while simply renaming the variable would silently switch all existing OpenWrt EROFS targets to LZMA.

Why it matters here: Prepared during rootfs compression evaluation (`firmware/rootfs`); Orbyt uses `lz4hc` for fast decompression on arm64 boards, so the patch is not carried in `patches/openwrt`.

What the patch does: Adds an explicit `TARGET_EROFS_COMPRESSION_LZ4HC` (default) / `TARGET_EROFS_COMPRESSION_LZMA` choice under `TARGET_ROOTFS_EROFS` in `Config-images.in` (selecting `KERNEL_EROFS_FS_ZIP_LZMA` when LZMA is chosen) and checks `CONFIG_TARGET_EROFS_COMPRESSION_LZMA` in `include/image.mk`.

Verification log: Applies cleanly with `git am` onto the pinned `openwrt` commit in `upstream.lock`, preserving `lz4hc,12` by default and switching `mkfs.erofs` to `lzma,109` when `CONFIG_TARGET_EROFS_COMPRESSION_LZMA=y`.

### config: kernel: expose F2FS transparent compression Kconfig options and kmod dependencies

Patch: `docs/upstream/0002-config-kernel-add-F2FS-compression-options.patch`, prepared for openwrt/openwrt (not carried in `patches/openwrt`).

Problem: `fstools` supports formatting and mounting an F2FS rootfs overlay with transparent compression (`fstools_overlay_compression_type=`), but `config/Config-kernel.in` exposes neither `KERNEL_F2FS_FS_COMPRESSION` nor its per-algorithm sub-options (`LZO`, `LZORLE`, `LZ4`, `LZ4HC`, `ZSTD`), and `kmod-fs-f2fs` lacks conditional dependencies on the compression library kmods.

Why it matters here: Orbyt mounts its `/overlay` on F2FS with Zstandard transparent compression (`fstools_overlay_compression_type=zstd` in `uboot/orbyt-ab.env`) by compiling F2FS and `zstd` support directly into the kernel (`CONFIG_F2FS_FS_COMPRESSION=y` and `CONFIG_F2FS_FS_ZSTD=y` in `config/kernel.config`, `firmware/rootfs`) rather than building `kmod-fs-f2fs` through OpenWrt's `Config-kernel.in`, so this `Config-kernel.in` and `kmod-fs-f2fs` patch is staged in `docs/upstream` for upstream submission.

What the patch does: Adds `KERNEL_F2FS_FS_COMPRESSION` and its algorithm symbols (`LZO`, `LZORLE`, `LZ4`, `LZ4HC`, `ZSTD`) to `config/Config-kernel.in` and adds conditional `+KERNEL_F2FS_FS_*:kmod-lib-*` dependencies to `KernelPackage/fs-f2fs` in `package/kernel/linux/modules/fs.mk`.

Verification log: Applies cleanly with `git am` onto the pinned `openwrt` commit in `upstream.lock` and configures all F2FS compression symbols non-interactively without unbound Kconfig prompts.

### uclient: ucode: succeed when uclient_http_redirect initiates a redirect

Patch: `docs/upstream/0003-uclient-ucode-succeed-when-uclient_http_redirect-red.patch` (adds `package/libs/uclient/patches/101-ucode-succeed-when-uclient_http_redirect-redirects.patch`), prepared for git.openwrt.org/project/uclient (not carried in `patches/openwrt`).

Problem: `uclient_http_redirect()` returns `true` (`1`) when it initiates a redirect, `false` (`0`) when the response does not redirect, and `-1` on error, whereas `uc_uclient_redirect()` in `ucode.c` returns `NULL` whenever `uclient_http_redirect(cl)` is non-zero—returning `null` to ucode callers even after sending the redirected request and returning `true` only when no redirect took place.

Why it matters here: The image carries no `ucode-mod-uclient`: `orbyt-sync` downloads with `curl`. The defect was found while it still followed GitHub's redirects through that module.

What the patch does: `uc_uclient_redirect()` in `ucode.c` returns `NULL` when `uclient_http_redirect(cl) <= 0` and `true` when `uclient_http_redirect(cl)` initiates the redirect.

Verification log: Applies cleanly with `git am` onto the pinned `openwrt` commit in `upstream.lock` after `patches/openwrt`; `client.redirect()` returned `true` after a `302 Found` in the release downloads that used it.
