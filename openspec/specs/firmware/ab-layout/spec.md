# firmware/ab-layout Specification

## Purpose
Define the dual-slot partition layout on each board's boot storage (SD card or eMMC) and the structure of both the full-disk factory image and the single-slot upgrade image supporting zero-downtime A/B upgrades and automatic rollback.

## Requirements

### Requirement: Four-partition dual-slot layout
Each board's boot disk—the microSD card on NanoPi R4S and eMMC on NanoPi R6S—SHALL use an MBR partition table containing four primary partitions in fixed order: `boot-A`, `root-A`, `boot-B`, and `root-B`. U-Boot and its redundant persistent environment SHALL reside in the unpartitioned space preceding the first partition. Each root partition SHALL contain a read-only EROFS root filesystem immediately followed by that slot's dedicated writable overlay.

#### Scenario: Inspect the partition table
- **WHEN** the boot disk's partition table is inspected after flashing the factory image
- **THEN** it defines four primary partitions in order (`boot-A`, `root-A`, `boot-B`, `root-B`) with unpartitioned space ahead of partition 1 reserved for U-Boot and its environment

### Requirement: Factory image
The factory image SHALL populate both slot A and slot B with identical firmware builds and SHALL default first boot after flashing to slot A.

#### Scenario: First boot
- **WHEN** the factory image is flashed to the boot disk and the board powers on
- **THEN** the system boots from slot A

#### Scenario: Slot B also boots
- **WHEN** a freshly flashed factory image is manually switched to slot B
- **THEN** the system boots cleanly from slot B

### Requirement: Single-slot upgrade image
The single-slot upgrade image SHALL bundle strictly one slot's boot-partition image, root-partition image, and target-device identification metadata. It MUST NOT include U-Boot binaries, a U-Boot environment image, or a disk partition table.

#### Scenario: Inspect upgrade image contents
- **WHEN** the archive members of a single-slot upgrade image are listed
- **THEN** only the single-slot boot payload, root payload, and device metadata are present, with no bootloader or partition table

### Requirement: Fits a 4 GB SD card
The complete dual-slot factory disk image SHALL fit within the usable capacity of a standard 4 GB microSD card.

#### Scenario: Write to a 4 GB card
- **WHEN** the factory image is written to a 4 GB microSD card
- **THEN** the write completes within capacity and both slots boot cleanly
