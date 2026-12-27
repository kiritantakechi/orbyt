# storage/data-disk Specification

## Purpose
Defines the USB SSD data disk's filesystem, subvolume layout, and mounting; how services that depend on the data disk wait for it to be ready before starting; where persistent logs live; and how the system degrades when the data disk is missing, so that write-heavy workloads stay off the boot disk.

## Requirements

### Requirement: Btrfs data disk and subvolume layout
The data disk SHALL use btrfs and contain four subvolumes, `containers`, `downloads`, `shares`, and `logs`, plus a `.snapshots` subvolume for storing snapshots. The disk SHALL be mounted at a fixed mount point with mount options that include zstd compression, noatime, nosuid and nodev, and each subvolume SHALL be at its own fixed path under it.

#### Scenario: Check mounts
- **WHEN** an initialized data disk is attached and the system boots
- **THEN** the disk is mounted at its fixed mount point with `compress=zstd`, `noatime`, `nosuid` and `nodev` among the mount options, and the four subvolumes are at their fixed paths

### Requirement: Data disk identified by UUID
The data disk SHALL be identified and mounted by filesystem UUID, independent of USB port position and device name. A disk whose UUID does not match MUST NOT be mounted at the data disk mount points.

#### Scenario: Move to another USB port
- **WHEN** the data disk is moved from one USB port to another and the system reboots
- **THEN** every subvolume is still mounted at its original mount point

#### Scenario: Insert another disk
- **WHEN** a disk with a different UUID is inserted
- **THEN** it is not mounted at the data disk mount points

### Requirement: A set-up that fails leaves nothing behind
A set-up of the data disk that fails SHALL leave the disk unmounted and nothing of its own in memory, and SHALL NOT name the disk as the data disk, so that it can be set up again without a reboot.

#### Scenario: Set-up that fails halfway
- **WHEN** a subvolume cannot be made while a USB disk is set up as the data disk
- **THEN** the set-up fails, the disk is mounted nowhere, no directory of the set-up's is left in memory, and the disk is not named as the data disk

### Requirement: Dependent services wait for the mount
Services that depend on the data disk (containers, file sharing, downloads) SHALL start only after their mount points are available, and SHALL restart when a mount point reappears. They MUST NOT write data to the boot disk while a mount point is absent. While no data disk is mounted at its mount point, nothing written under the mount point SHALL reach the boot disk, whether the disk is not yet mounted or was unmounted while something used it.

#### Scenario: Data disk mounts late
- **WHEN** the data disk mounts 30 seconds late during boot
- **THEN** the container and file-sharing services start running only after the mount completes, and no new data is written to the same-named directories on the boot disk

#### Scenario: Data disk removed while in use
- **WHEN** the data disk is unmounted, as a removal of its device unmounts it, while the system uses it
- **THEN** what is written under its mount point does not reach the boot disk, and once the disk is mounted again its subvolumes are at their paths

### Requirement: Degraded mode without the data disk
When the data disk is absent, the services that depend on it SHALL NOT start, and routing, firewall, NAT, proxy, DNS, and VPN MUST keep working normally.

#### Scenario: Boot without the data disk
- **WHEN** the system boots without the data disk
- **THEN** LAN clients have normal internet access, the container and file-sharing services are not running, and the health check still passes

### Requirement: Persistent logs on the data disk
System logs SHALL be written continuously to the `logs` subvolume while the data disk is available, and SHALL rotate when they reach the size limit. The boot disk MUST NOT hold persistent logs. The log daemon SHALL keep 1 MiB of the logs in memory, whatever their size limit.

#### Scenario: View logs after reboot
- **WHEN** the system runs for a while and then reboots
- **THEN** the logs from before the reboot are still kept in `logs`

#### Scenario: The log kept in memory
- **WHEN** the system runs with its logs on the data disk
- **THEN** the log daemon's buffer in memory is 1 MiB

#### Scenario: The data disk back after a removal
- **WHEN** the data disk is pulled out while the system runs and plugged in again, before the services have acted on its removal
- **THEN** once they have acted on its removal and its return, the system's log is written to `logs` again

### Requirement: Periodic read-only snapshots
`containers` and `shares` SHALL each get a daily read-only snapshot, stored in `.snapshots`, and what the daily job says SHALL go to the system log. Each SHALL keep the snapshots of the 7 most recent days on which it got one, however long ago those days are, and no other. The administrator SHALL be able to take a snapshot manually at any time, and to restore a single file from a snapshot.

#### Scenario: Expired snapshots are pruned
- **WHEN** the system has been running for more than 8 days
- **THEN** `.snapshots` retains only the 7 most recent daily snapshots for each of the two subvolumes

#### Scenario: Snapshots after a long time off
- **WHEN** the system ran for 7 days, then stayed off for 10, and its daily job runs once after it is back
- **THEN** `.snapshots` retains, for each of the two subvolumes, the snapshot of the day it came back and those of the 6 most recent days before

#### Scenario: Daily job that fails
- **WHEN** the daily job cannot take a snapshot
- **THEN** the system log says why

#### Scenario: Manual snapshot
- **WHEN** the administrator runs the manual snapshot command
- **THEN** a read-only snapshot with the current timestamp appears in `.snapshots`

#### Scenario: Restore a file from a snapshot
- **WHEN** a file in a share is deleted after a snapshot, and the administrator restores it from the snapshot as documented
- **THEN** the restored file matches its content before deletion

### Requirement: The proxy's state follows the data disk
The proxy's backend SHALL keep its data directory (honk its state database and geodata, sing-box its cache) on the data disk while the data disk is mounted and writable, and in RAM otherwise, and never on the boot disk. The data disk's mount and unmount SHALL restart a running backend onto it and off it, and a stop of the backend SHALL hold whether it comes before, during or after that restart; the backend SHALL proxy with or without the data disk.

#### Scenario: Boot without the data disk
- **WHEN** the router boots without the data disk, the proxy on
- **THEN** the backend proxies with its state in RAM, and the boot disk holds nothing of it

#### Scenario: Data disk mounted and unmounted
- **WHEN** the data disk is mounted while the backend runs, then unmounted, then mounted again
- **THEN** the backend runs with its state on the data disk, then in RAM, then on the data disk again, and the boot disk holds nothing of it

#### Scenario: Proxy stopped as the data disk goes
- **WHEN** the data disk is unmounted while the backend runs, and the backend is stopped before procd has acted on the unmount
- **THEN** the backend stays stopped

### Requirement: The containers follow the data disk
When the data disk is unmounted while the system runs, every container SHALL end, as at a power cut, and nothing of what ran SHALL stay behind. Once the disk is mounted again, the declared containers SHALL start from it as after a boot, without a reboot, whatever the container runtime was doing when the disk went.

#### Scenario: Data disk pulled out while a Pod runs
- **WHEN** the data disk is pulled out while a declared Pod runs, and plugged in again later
- **THEN** the Pod's containers end while the disk is out, and the Pod runs and serves its files from the disk once it is back

#### Scenario: Data disk pulled out while a Pod starts
- **WHEN** the data disk is pulled out once the container runtime has given a starting Pod its address and before it has recorded so on the disk, and is plugged in again
- **THEN** the Pod runs and serves its files from the disk

### Requirement: The data disk in the web interface
The web interface SHALL show whether the data disk is mounted, which disk it is, its size and use, and the snapshots of each snapshotted subvolume, and SHALL take snapshots on request as the snapshot command does. It SHALL list the USB disks, set one up as the data disk as the set-up command does, and take in a disk that already holds a data disk's filesystem, one disk at a time.

#### Scenario: The data disk's page
- **WHEN** a logged-in administrator opens the data disk's page
- **THEN** it shows the mounted data disk with its UUID, size and use, and the snapshots the disk holds

#### Scenario: A snapshot from the page
- **WHEN** the administrator takes snapshots from the page
- **THEN** a new read-only snapshot of each snapshotted subvolume is listed

#### Scenario: A disk set up from the page
- **WHEN** the administrator sets up an empty USB disk from the page, typing its device name again, on a router without a data disk
- **THEN** the disk holds the data disk's filesystem and subvolumes and is mounted as the data disk

#### Scenario: A wrong name typed
- **WHEN** a set-up of a USB disk is asked for with a typed name that is not the disk's
- **THEN** it is refused, and the disk is unchanged

#### Scenario: An existing data disk taken in
- **WHEN** the administrator takes in, from the page, a USB disk that holds a data disk's filesystem, on a router that names no data disk
- **THEN** the disk is mounted as the data disk with what it held, and is named by its UUID

#### Scenario: A set-up while another runs
- **WHEN** a set-up or a take-in of a USB disk is asked for, from the page or with the command, while another runs
- **THEN** it is refused, and the disk is unchanged
