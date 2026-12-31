# firmware/rootfs Specification

## Purpose
Define the physical boot-chain layout ahead of the root partitions and the filesystems inside each slot: an immutable `lz4hc`-compressed EROFS root filesystem paired with a `zstd`-compressed F2FS writable overlay.

## Requirements

### Requirement: EROFS root filesystem
Each slot's read-only root filesystem SHALL be formatted as EROFS compressed with `lz4hc`. Builds MUST NOT emit `squashfs` or `ext4` rootfs images.

#### Scenario: Check build artifacts
- **WHEN** a board's build output directory is inspected
- **THEN** all produced firmware images use EROFS and zero `squashfs` or `ext4` rootfs artifacts exist

#### Scenario: Check mounts on the router
- **WHEN** active filesystem mounts are inspected on a booted router
- **THEN** `/rom` is mounted with filesystem type `erofs`

### Requirement: Writable layer is zstd-compressed f2fs
Each slot's writable `/overlay` SHALL occupy the tail of that slot's root partition immediately following the EROFS image, formatted as F2FS with filesystem-level compression enabled and mounted using `zstd` compression.

#### Scenario: First boot creates the overlay
- **WHEN** a freshly flashed slot boots for the first time
- **THEN** `/overlay` is formatted as `f2fs` and mounted with `zstd` compression active

### Requirement: A full writable layer keeps its settings
The firmware SHALL withhold 4 MiB of the writable layer from every writer, `root` included, from each boot on, so that the next boot can always mount it. A UCI commit that finds no room SHALL fail and leave the previous configuration file whole.

#### Scenario: A change and a reboot on a full disk
- **WHEN** a file fills the writable layer, an administrator commits a changed setting, and the router reboots
- **THEN** the commit fails with the configuration file unchanged, and the router boots with its own settings from the persistent `/overlay`

### Requirement: Factory reset clears only the writable layer
Performing a factory reset SHALL wipe and reinitialize solely the active slot's writable F2FS overlay while leaving the underlying read-only EROFS image bit-for-bit intact.

#### Scenario: Factory reset
- **WHEN** an administrator triggers a factory reset and reboots
- **THEN** system settings revert to factory defaults on a freshly initialized `/overlay` while `/rom` retains its original flash-time contents

### Requirement: Complete boot chain
Every board's factory disk image SHALL embed the complete Rockchip boot chain required to cold-boot physical hardware without external scripts or manual setup:
- sector `64`: the SoC SPL/TPL `idbloader` (`RK3399` loader on NanoPi R4S; `RK3588` DDR-init loader on NanoPi R6S);
- sector `16384`: the board-specific U-Boot + TF-A FIT image containing compiled-in A/B slot-selection logic (`firmware/boot-rollback`) with no external `boot.scr`.

#### Scenario: Inspect the boot chain
- **WHEN** the unpartitioned bootloader sectors of a built factory image are inspected (complementing QEMU boots, which use QEMU's own U-Boot binary)
- **THEN**:
  - sector `64` contains a valid Rockchip loader for the target SoC;
  - sector `16384` contains a U-Boot FIT whose default configuration matches the board compatible string, bundles TF-A, and boots via `run orbyt_boot`

### Requirement: The board's device tree in each slot's kernel FIT
Both `boot-A` and `boot-B` partitions in the factory image SHALL store a kernel FIT image whose default configuration bundles the target board's device tree with all onboard Ethernet and PCIe controllers enabled.

#### Scenario: Inspect the slots' kernel FITs
- **WHEN** the kernel FIT images inside `boot-A` and `boot-B` of a factory image are inspected
- **THEN** each carries a default FDT compatible with the board and SoC and marks the board's Ethernet MACs and PCIe controllers `okay`
