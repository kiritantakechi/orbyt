# Installing

The factory image contains a complete disk image: the SoC loader, U-Boot with TF-A, U-Boot's redundant environment, and both system slots (`A` and `B`) with their overlays ([ab-layout.md](ab-layout.md)). Write the factory image to the board's boot disk once; all subsequent updates write only the inactive slot and preserve configuration ([release-flow.md](release-flow.md)).

The boot disk is the microSD card on the NanoPi R4S and the onboard eMMC on the NanoPi R6S. Image filenames include the board's OpenWrt device identifier (`friendlyarm_nanopi-r4s` or `friendlyarm_nanopi-r6s`). Writing a factory image overwrites the entire target disk.

Because initial flashing bypasses on-device signature verification, verify the downloaded factory image's Sigstore build provenance attestation on your workstation first (`gh` is included in `nix develop .#quality`; see [release-flow.md](release-flow.md)):

```sh
gh attestation verify orbyt-rockchip-armv8-friendlyarm_nanopi-r4s-erofs-factory.img.gz \
  --repo kiritantakechi/orbyt --signer-workflow kiritantakechi/orbyt/.github/workflows/build.yml
```

On first boot, the board starts slot A with factory defaults and listens on `10.0.0.1`; continue setup in [ops.md](ops.md).

## NanoPi R4S

Confirm the microSD block device path on your workstation, then stream the decompressed image directly to the card:

```sh
gzip -dc orbyt-rockchip-armv8-friendlyarm_nanopi-r4s-erofs-factory.img.gz | sudo dd of=/dev/<sd> bs=4M conv=fsync
```

## NanoPi R6S

**Method 1: From Linux booted off a microSD card.** Boot the R6S from a microSD card running any Linux image (such as a FriendlyElec SD image), copy the Orbyt factory image onto it, identify the eMMC block device (`MMC` in `/sys/block/mmcblk*/device/type`, as opposed to `SD`), and write the image:

```sh
grep . /sys/block/mmcblk*/device/type
gzip -dc orbyt-rockchip-armv8-friendlyarm_nanopi-r6s-erofs-factory.img.gz | dd of=/dev/mmcblk<N> bs=4M conv=fsync
```

Power off, remove the microSD card, and power on to boot Orbyt from eMMC.

**Method 2: Over USB in Maskrom mode.** If the eMMC contains no bootable loader, the RK3588S boot ROM enters USB Maskrom mode automatically (or hold the `MASK` button while applying power; it may take a few tries). Connect the board's USB 3.0 port to your workstation with a USB-A to USB-A cable: the USB-C port carries power alone. You need `rkdeveloptool` on the workstation and Rockchip's RK3588 USB loader, which `rkbin` holds in parts and its x86-64 Linux tool `boot_merger` puts together ([supply-chain/rkbin.md](supply-chain/rkbin.md)):

```sh
git init rkbin && cd rkbin
git fetch --depth 1 https://github.com/rockchip-linux/rkbin 74213af1e952c4683d2e35952507133b61394862
git checkout FETCH_HEAD
./tools/boot_merger RKBOOT/RK3588MINIALL.ini    # writes rk3588_spl_loader_v<version>.bin
```

Decompress the factory image, load the loader, and flash sector `0`:

```sh
gzip -dk orbyt-rockchip-armv8-friendlyarm_nanopi-r6s-erofs-factory.img.gz
rkdeveloptool db rk3588_spl_loader_v<version>.bin
rkdeveloptool wl 0 orbyt-rockchip-armv8-friendlyarm_nanopi-r6s-erofs-factory.img
rkdeveloptool rd
```

## Recovery

Failed firmware upgrades automatically roll back to the previous slot without manual intervention ([ab-layout.md](ab-layout.md)). Because single-slot upgrade images never touch the bootloader region, only flashing a broken factory image can corrupt U-Boot, and re-flashing a verified factory image restores the board:

- **NanoPi R4S:** re-flash the microSD card on a workstation as shown above.
- **NanoPi R6S:** re-flash over USB in Maskrom mode, which is handled directly by the SoC boot ROM regardless of eMMC contents.
