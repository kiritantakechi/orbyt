# Undefined behavior

Orbyt compiles all target userspace packages at `-O3` (`config/toolchain.seed`). Aggressive compiler optimizations assume strict adherence to C and C++ language rules: signed integer overflows, out-of-bounds accesses, unaligned pointer dereferences, or uninitialized reads that appeared benign at `-O2` can miscompile silently under `-O3` and LTO. Orbyt fixes undefined behavior in source code via upstream-bound patches rather than masking it behind global flags such as `-fwrapv` or `-fno-strict-aliasing` (`quality/undefined-behavior`).

Two complementary mechanisms enforce this standard: compile-time GCC UB-indicative warning audits and weekly runtime UBSan trap runs.

## Compile-time UB-indicative warnings

`UB_WARNINGS` in `scripts/lib/warnings.sh` tracks the fourteen GCC diagnostics indicative of undefined behavior during optimization:

| Category | GCC warning flags |
|---|---|
| Out-of-bounds access | `-Warray-bounds`, `-Wstringop-overflow`, `-Wstringop-overread`, `-Waggressive-loop-optimizations` |
| Uninitialized reads | `-Wuninitialized`, `-Wmaybe-uninitialized` |
| Object lifetime | `-Wuse-after-free`, `-Wdangling-pointer`, `-Wfree-nonheap-object` |
| Bit shifts | `-Wshift-count-overflow`, `-Wshift-count-negative`, `-Wshift-negative-value` |
| Aliasing and alignment | `-Wstrict-aliasing`, `-Waddress-of-packed-member` |

Because some upstream packages omit `-Wall` (and `-Wshift-negative-value` is outside `-Wall`), `CONFIG_TARGET_OPTIMIZATION` in `config/toolchain.seed` enables the non-default flags explicitly across all target packages. The Linux kernel compiles under its own Kbuild warning set and is outside this register.

### Warning collection (`warnings.json`)

At the end of every target build, `scripts/build.sh` emits `out/<board>/<profile>/warnings.json` listing every UB-indicative diagnostic emitted by packages shipped in the image:

- **Package**: source package identifier (its `Makefile` directory name).
- **File**: source path stripped of build-directory prefixes (package-relative such as `src/cache.c`, or toolchain-relative such as `include/fortify/string.h`).
- **Function**: enclosing function reported by GCC (for inlined code, the outermost caller and call-site line; empty string at file scope).

Reliable extraction under parallel LTO builds relies on deterministic linker and job-output serialization:

- `libtool` 2.6.2+ forwards `-W*` flags to LTO link steps, and `mold` 2.42.1+ passes input objects in deterministic command-line order so LTO link-time diagnostics are reproducible;
- GNU Make job synchronization is enabled for both package builds (openwrt patch 0005) and GCC LTRANS parallel jobs (openwrt patch 0015) so multi-line inline-expansion traces never interleave in `logs/<package>/compile.txt`;
- because OpenWrt overwrites `compile.txt` even on no-op or repack-only passes, `scripts/build.sh` updates persisted per-package warning snapshots in `build_dir/target-*/orbyt-warnings` strictly for packages that executed a `compile` stage according to `logs/build-time-<build>.tsv`, preserving accurate full-image reports across incremental builds.

### Automated warning gate

`tests/quality/test_undefined_behavior.py` compares `warnings.json` against `tests/reviewed-warnings.toml`:

- **Unreviewed warning**: any diagnostic absent from `tests/reviewed-warnings.toml` fails the suite with package, flag, file, function, and line.
- **Stale review**: any `tests/reviewed-warnings.toml` entry no longer emitted by the build fails the suite so resolved entries are removed promptly.

Run the warning audit standalone against a built board with `just test r4s dev quality/test_undefined_behavior.py`.

### Triaging a warning

1. Inspect the flagged source function and every call path leading into it, paying particular attention to value-range assumptions noted in GCC's `-Wmaybe-uninitialized` or `-Wstringop-*` sub-notes.
2. **Real defect**: patch the package (`patches/openwrt/` or `patches/packages/`) with `Upstream-Status: Pending` and document it in [patches.md](patches.md).
3. **False positive**: record an entry in `tests/reviewed-warnings.toml` naming `package`, `option`, `file`, `function`, and a precise proof of the invariant that keeps the code well-defined (entries match by function rather than line number so unrelated line shifts do not break reviews; set `boards` when `-mcpu` scheduling differences emit the warning on one board only).

Warnings are never suppressed with `#pragma GCC diagnostic` or `-Wno-*` flags.

## Runtime UBSan verification

Static dataflow warnings cannot catch every dynamic path. The `ubsan` build profile instruments every target package with trapping UndefinedBehaviorSanitizer so any undefined operation executed during system tests terminates the offending process immediately.

- **Profile composition (`config/ubsan.seed`)**: appends `-fsanitize=undefined -fsanitize-trap=undefined` to `CONFIG_TARGET_OPTIMIZATION` as a board-stage seed (`config/profiles`). Checks compile directly to `brk #0x3e8` instructions on `arm64` without requiring `libubsan` (absent on `musl`). Because the seed applies only at the board stage, `ubsan` reuses the standard `ci` toolchain (leaving `musl`, `libgcc`, `libstdc++`, and the kernel uninstrumented), builds into isolated `build_dir/target-*_<board>_ubsan` and `out/<board>/ubsan` directories, and retains ELF symbol tables (`strip --strip-debug` instead of `sstrip`) for trap symbolization.
- **Preserving traps across LTO links**: GCC emits UBSan trap checks during LTO code generation at link time and requires `-fsanitize=undefined -fsanitize-trap=undefined` on the linker command line. OpenWrt's build rules forward sanitizer flags to `LDFLAGS` (openwrt patch 0006), `libtool` preserves `-fsanitize*` flags (openwrt patch 0013), packages shipping stale bundled `libtool` scripts are switched to the host `libtool` or patched directly (`binutils` in openwrt patch 0050, `db` in packages patch 0002, enforced by a build-time check in openwrt patch 0007), and Rust links forward sanitizer flags for C FFI crates (openwrt patch 0010). After building, `scripts/build.sh` verifies that zero ELF binaries in the rootfs reference unresolved `__ubsan_*` runtime symbols.
- **Trap capture and symbolization**: `ubsan` images include `orbyt-ubsan-probe`, which enables arm64 `debug.exception-trace` so `SIGTRAP` kills log process name, PID, binary path, and file offset to `dmesg`. After every test (and before VM snapshot rollback or across reboots), `tests/orbyt_tests/device/ubsan.py` scans the kernel log, resolves offsets against the unstripped rootfs binaries, and fails the responsible test with the exact trapping function (`orbyt-ubsan-probe` intentionally triggers a signed overflow in the `"Trap during a system test"` test to prove end-to-end trap detection).

Run a full local UBSan build and test pass with:

```sh
just build r4s ubsan
just test r4s ubsan
```

(`test_undefined_behavior.py` skips the static warning-register comparison under `ubsan` because sanitizer instrumentation alters GCC's middle-end value-range diagnostics.)

### Weekly CI schedule

`.github/workflows/ubsan.yml` runs every Saturday at 18:00 UTC (and via manual dispatch) against `main`, restoring `main`'s cached toolchain, building both boards under `ubsan`, and executing every system-test suite in reversed test order (`--reversed`). Because its objects carry sanitizer traps, `ubsan.yml` saves zero compiler caches, prunes no caches, and signs or publishes nothing.

### Defects uncovered by UBSan

Every runtime trap uncovered in upstream packages shipped by Orbyt is fixed at the source with a `Pending` upstream patch ([patches.md](patches.md)):

| Component | Fault caught by UBSan | Patch |
|---|---|---|
| `nftables` (`ct_print()`) | Flexible-array object-size check without explicit initializer | openwrt 0016 |
| `fstools` (`block info`) | Unaligned UUID read while probing Btrfs superblocks | openwrt 0043 |
| `libubox` (`ubus call`) | Unaligned 64-bit integer read | openwrt 0051 |
| `ncurses` (`convert_32bits()`) | Left shift into signed `int` sign bit during `zsh` startup in web terminal | openwrt 0052 |
| `busybox` (`printf`) | Null-pointer subtraction on every `printf` invocation | openwrt 0056 |
| `ucode` (`ubus` module) | Unaligned 64-bit read during `uhttpd` and metrics `ubus` replies | openwrt 0057 |
| `ucode` (`ucode -c`) | `fwrite` from null pointer on empty vector while precompiling LuCI templates | openwrt 0058 |
| `netifd` | Container-of offset calculation from null pointer when adding delegated IPv6 prefixes | openwrt 0062 |
| `qosify` | Unaligned IP header access (2-byte offset) while parsing DNS replies | openwrt 0065 |
| `odhcp6c` | Zero-length VLA instantiation when building initial DHCPv6 Solicit | openwrt 0068 |
| `pppd` | Signed integer overflow during RNG seeding on startup | openwrt 0074 |
| LuCI string hash | Left shift of negative signed byte on Simplified Chinese pages | luci 0003 |
| `luci-bwc` | Unaligned timestamp read in bandwidth/load ring buffer | luci 0007 |
