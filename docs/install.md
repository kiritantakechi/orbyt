# Installing

The factory image holds the whole disk: the bootloader, both slots and the configuration partition ([ab-layout.md](ab-layout.md)). Write it to the board's boot disk once; every later upgrade writes one slot and keeps the configuration ([release-flow.md](release-flow.md)).

The boot disk is the NanoPi R4S's SD card or the NanoPi R6S's eMMC. The image's name carries the board's OpenWrt device, `friendlyarm_nanopi-r4s` or `friendlyarm_nanopi-r6s`. Writing it erases the disk.

Nothing on the board checks the image you write, so check it yourself first. On Linux or macOS, `gh` (the quality shell's, `nix develop`) proves that this repository's workflow built it ([release-flow.md](release-flow.md), Verifying a release):

```sh
gh attestation verify orbyt-rockchip-armv8-friendlyarm_nanopi-r4s-erofs-factory.img.gz \
    --repo kiritantakechi/orbyt --signer-workflow kiritantakechi/orbyt/.github/workflows/build.yml
```

The board then boots slot A with the image's own configuration and answers at 10.0.0.1; [ops.md](ops.md) goes on from there.

## NanoPi R4S

Write the image to the SD card on a computer, and check the device's name first:

```sh
gzip -dc orbyt-rockchip-armv8-friendlyarm_nanopi-r4s-erofs-factory.img.gz | sudo dd of=/dev/<sd> bs=4M conv=fsync
```

## NanoPi R6S

**From a system on an SD card.** Boot the R6S from an SD card with any Linux system (FriendlyElec's own images will do), copy the factory image onto it, and write the image to the eMMC. The eMMC is the MMC device whose type is `MMC`; an SD card's is `SD`:

```sh
grep . /sys/block/mmcblk*/device/type
gzip -dc orbyt-rockchip-armv8-friendlyarm_nanopi-r6s-erofs-factory.img.gz | dd of=/dev/mmcblk<N> bs=4M conv=fsync
```

Power off, take the SD card out, and power on again: the R6S boots from its eMMC.

**Over USB, in maskrom mode.** When the eMMC holds no loader the boot ROM can run, it waits for a computer on USB. Hold the MASK button while powering the R6S on, connected to the computer as FriendlyElec's wiki shows for maskrom mode. Then write the unpacked factory image with `rkdeveloptool`, which first loads rkbin's RK3588 USB loader (`bin/rk35/rk3588_spl_loader_v<version>.bin`; [supply-chain/rkbin.md](supply-chain/rkbin.md)) into the board:

```sh
gzip -dk orbyt-rockchip-armv8-friendlyarm_nanopi-r6s-erofs-factory.img.gz
rkdeveloptool db rk3588_spl_loader_v<version>.bin
rkdeveloptool wl 0 orbyt-rockchip-armv8-friendlyarm_nanopi-r6s-erofs-factory.img
rkdeveloptool rd
```

## Recovery

A system that does not boot rolls back to the other slot on its own ([ab-layout.md](ab-layout.md)). Only a factory image writes the bootloader, so only a factory image can break it, and writing a working one repairs it:

- **NanoPi R4S:** on a computer, as above.
- **NanoPi R6S:** in maskrom mode, as above. The boot ROM offers it whatever the eMMC holds.
