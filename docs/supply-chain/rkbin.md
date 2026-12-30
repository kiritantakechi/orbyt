# rkbin: Rockchip RK3588 DRAM initialization blob

The NanoPi R6S boot chain includes a single vendor binary without public source code: Rockchip's RK3588 DRAM training firmware from `rkbin`. By contrast, every stage of the NanoPi R4S boot chain compiles entirely from source.

| Board | Boot stage | Provenance |
|---|---|---|
| NanoPi R4S (RK3399) | DRAM initialization (TPL) and SPL | U-Boot 2026.10, compiled from source |
| | TF-A (`BL31`) | `arm-trusted-firmware-rockchip` 2.15.0, compiled from source |
| NanoPi R6S (RK3588S) | DRAM initialization (TPL slot) | `rkbin` (`rk35/rk3588_ddr_lp4_2112MHz_lp5_2400MHz_v1.19.bin`), vendor binary |
| | SPL | U-Boot 2026.10, compiled from source |
| | TF-A (`BL31`) | `arm-trusted-firmware-rockchip` 2.15.0, compiled from source |

## Pinned artifact

OpenWrt's `package/boot/rkbin` fetches `https://github.com/rockchip-linux/rkbin` at commit `74213af1e952c4683d2e35952507133b61394862` (2025-06-13) and verifies the archive against `PKG_MIRROR_HASH` `4b801b1301ae297f660340617b5f398b23a3f0b43bc7f0ef42c21f0f43eb8990`. Because `upstream.lock` pins the `openwrt` tree, the blob cannot change except through an audited `openwrt` bump that passes the multi-board upgrade drill.

## Why a binary is required

- On power-up, the RK3588S boot ROM loads the TPL stage into internal SRAM before external DRAM is initialized; that stage trains LPDDR4x/LPDDR5 memory timings and returns control to the boot ROM to load U-Boot SPL.
- Rockchip has not released source code or register documentation sufficient for mainline U-Boot to implement native RK3588 DRAM training, so upstream OpenWrt builds all RK358x U-Boot targets (`U-Boot/rk358x/Default` in `package/boot/uboot-rockchip`) with this blob as `ROCKCHIP_TPL`. Mainline U-Boot supports open-source DRAM training on the RK3399, so the NanoPi R4S uses zero `rkbin` files.

## Residual risks

- **Opaque early execution:** the blob executes in SRAM at full SoC privilege prior to SPL and TF-A, placing R6S early-boot integrity under trust in Rockchip's build pipeline.
- **Broad upstream repository:** `rockchip-linux/rkbin` contains prebuilt binaries for many Rockchip SoCs, though the R6S U-Boot recipe extracts and embeds only `rk3588_ddr_lp4_2112MHz_lp5_2400MHz_v1.19.bin`.
- **Updates coupled to `openwrt` bumps:** an upstream `package/boot/rkbin` update changes the R6S factory image's `idbloader` (single-slot `sysupgrade` images never contain U-Boot or `idbloader`, so running boards update their loader only when a factory image is flashed).

USB Maskrom recovery on a bricked R6S ([install.md](../install.md)) also loads a USB loader (`rk3588_spl_loader_v<version>.bin`) transiently from the workstation. `rkbin` ships its parts, and its prebuilt `tools/boot_merger` puts them together by `RKBOOT/RK3588MINIALL.ini`; neither the tool nor the loader is ever included in firmware images.
