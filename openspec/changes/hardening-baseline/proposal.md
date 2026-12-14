# Proposal

## Why

On 2026-12-13 the maintainer asked where Orbyt could still be modernized ("你觉得现在哪里还有可以现代化升级的") and chose every proposal of the survey, each in a pull request of its own ("11 项全部做"). This change is the first, the hardening baseline, which waited for the BBRv3 migration (#34) and started on 2026-12-14 ("开吧"); with it go the pins found lagging behind upstream on the way.

The kernel has none of the Kernel Self Protection Project's recommendations that OpenWrt's generic configuration leaves off: no KASLR, no shadow call stack, no stack initialization, no random syscall stack offset, no LSM. And it is built with the regular stack protector although rockchip's configuration chooses the strong one: OpenWrt writes its own choice after every layer, and its default is regular. The packages are built with the regular stack protector, PIE for the few that ask for it, and `_FORTIFY_SOURCE=1`, which the toolchain's fortify-headers 1.1 cannot exceed: at 1.1 every level is level 1.

The pins behind upstream: the BPF compiler at LLVM 21 where nixpkgs has 23, doona's Node.js at 24 where 26 is the LTS, and the packages feed's crun 1.28 and podman 6.1.2 where 1.31 and 6.2.1, released more than seven days ago, carry security fixes.

## What Changes

- **Kernel hardening**: the strong stack protector through OpenWrt's own option; KASLR, a random kernel stack offset per syscall, a shadow call stack, zeroed stack variables and cleared call-used registers, random kmalloc caches, a stop on a corrupted list, the W+X check, BPF through the JIT only, the kernel log for root, no line discipline autoload, no forced `/proc/<pid>/mem` writes; Landlock and Yama.
- **KASLR's seed**: the boards' U-Boot keeps the SoC's RNG driver, from which it writes `/chosen/kaslr-seed`.
- **Hardened packages**: the strong stack protector, PIE for every package, `_FORTIFY_SOURCE=3`, through OpenWrt's options; fortify-headers 3.0.3 (openwrt patch 0066), the first version that implements level 3, with its `sprintf()` made to trap at a full buffer (0068). The manifest records the fortify headers' version.
- **Pins**: LLVM 23 for BPF, Node.js 26 for doona (flake), crun 1.31 (packages patch 0045), podman 6.2.1 (packages patch 0046).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/kernel`: kernel hardening, a kernel at a random address, Landlock and Yama (new requirements).
- `firmware/toolchain`: hardened packages (new requirement).

## Impact

- `config/kernel.seed`, `config/kernel.config`, `config/toolchain.seed`, `uboot/rockchip.config`, `flake.nix`, `scripts/build.sh` (the manifest).
- Patches: openwrt 0066 (fortify-headers 3.0.3) and 0068 (its `sprintf()` trap), packages 0045 (crun 1.31), 0046 (podman 6.2.1), 0048 (catatonit as a static PIE) and 0056 (podman as a PIE), luci 0009 (rrdns's `snprintf()` size), with their write-ups in `docs/patches.md`.
- `tests/firmware/test_kernel.py`, `tests/firmware/test_toolchain.py`, `tests/orbyt_tests/model/elf.py`, `tests/orbyt_tests/model/outputs.py`, the manifest fixture and their unit tests; `tests/reviewed-warnings.toml` for the warnings the build's new flags change.
- `docs/kernel.md`, `docs/optimization.md`.
- Every package and the toolchain are built anew: the toolchain's key changes with fortify-headers and the seeds.
- CI: the configuration and the patches change, so the pull request runs the full build, the host toolchain included.
