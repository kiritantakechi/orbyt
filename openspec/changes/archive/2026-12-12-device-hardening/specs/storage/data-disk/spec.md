# Spec Delta

## MODIFIED Requirements

### Requirement: Btrfs data disk and subvolume layout
The data disk SHALL use btrfs and contain four subvolumes, `containers`, `downloads`, `shares`, and `logs`, plus a `.snapshots` subvolume for storing snapshots. The disk SHALL be mounted at a fixed mount point with mount options that include zstd compression, noatime, nosuid and nodev, and each subvolume SHALL be at its own fixed path under it.

#### Scenario: Check mounts
- **WHEN** an initialized data disk is attached and the system boots
- **THEN** the disk is mounted at its fixed mount point with `compress=zstd`, `noatime`, `nosuid` and `nodev` among the mount options, and the four subvolumes are at their fixed paths
