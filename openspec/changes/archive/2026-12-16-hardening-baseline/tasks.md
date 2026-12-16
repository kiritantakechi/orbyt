# Tasks

## 1. Kernel (design D1)

- [x] 1.1 `config/kernel.seed`: `KERNEL_CC_STACKPROTECTOR_STRONG`, `KERNEL_SECURITY`, `KERNEL_SECURITY_NETWORK`.
- [x] 1.2 `config/kernel.config`: the hardening group, Landlock and Yama.
- [x] 1.3 `uboot/rockchip.config`: `DM_RNG`, `RNG_ROCKCHIP`.
- [x] 1.4 `tests/firmware/test_kernel.py`: the options, KASLR at boot, the bootloader's seed, the security modules.
- [x] 1.5 `docs/kernel.md`: the hardening section, the seed's sources row.

  Verify: the configuration OpenWrt composes from the pinned tree has the options and no other change (`listnewconfig` empty, `olddefconfig` changes nothing else); the kernel and every module it enables compile for arm64 with GCC 15.3, with the shadow call stack in the code; both boards' U-Boot configurations seed KASLR.

## 2. Packages (design D2, D3)

- [x] 2.1 `config/toolchain.seed`: `CONFIG_PKG_CC_STACKPROTECTOR_STRONG`, `CONFIG_PKG_ASLR_PIE_ALL`, `CONFIG_PKG_FORTIFY_SOURCE_3`.
- [x] 2.2 Openwrt patch 0066: fortify-headers 3.0.3, its write-up in `docs/patches.md`.
- [x] 2.3 Openwrt patch 0068: fortify-headers' `sprintf()` and `vsprintf()` trap at a full buffer, its write-up.
- [x] 2.4 The manifest records `fortify_headers` (`scripts/build.sh`, `tests/orbyt_tests/model/outputs.py`, the fixture).
- [x] 2.5 `tests/orbyt_tests/model/elf.py`: `is_position_dependent()`; `tests/firmware/test_toolchain.py`: the flags, the headers' version, no fixed-address program.
- [x] 2.6 `docs/optimization.md`: the flags table, the hardening paragraph, its opt-out register.
- [x] 2.7 Packages patch 0048: catatonit, the one program left at a fixed address, links as a static PIE; its write-up.
- [x] 2.8 Packages patch 0056: podman builds with `-buildmode pie`; `text_relocations()` and the image test that no file has its code relocated; its write-up.
- [x] 2.9 Luci patch 0009: rpcd-mod-rrdns gives `snprintf()` the room its name has left, which a level 3 check traps on; its write-up.
- [x] 2.10 Every package of both boards builds; opt-outs registered, and `tests/reviewed-warnings.toml` reviewed for the warnings the flags change.

  Verify: ucode's flags, as its build evaluates them, end with the three options; fortify-headers 3.0.3 compiles a program that uses every fortified header at levels 1 to 3, C89 to C23, warning-free with the headers on `-I`, as OpenWrt includes them; fortify-headers' own tests pass at levels 1 to 3 in qemu-user with 0068, its two new ones failing without it; podman, quadlet and rootlessport are PIEs without text relocations, and `podman --version` runs in qemu-user; `just check` and `just unit-test` pass.

## 3. Pins (design D4)

- [x] 3.1 `flake.nix`: `llvmPackages_23`, `nodejs_26`.
- [x] 3.2 Packages patches 0045 (crun 1.31) and 0046 (podman 6.2.1), their write-ups.

  Verify: the packages series applies; both packages' own patches apply without fuzz or offset; their downloads match `PKG_HASH` and `PKG_MIRROR_HASH`.

## 4. Verification

- [x] 4.1 CI on the branch: the check job, and every suite on both boards.

  Verify: every job passes; the run recorded in `docs/ci.md`.
