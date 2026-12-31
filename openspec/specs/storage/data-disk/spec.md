# storage/data-disk Specification

## Purpose
Define the external USB SSD data-disk architecture—`btrfs` subvolume layout, UUID-pinned mounting, service lifecycle ordering, persistent logging, daily read-only snapshots, dynamic proxy/container state migration, and graceful degraded operation without writes spilling onto the internal boot disk.

## Requirements

### Requirement: Btrfs data disk and subvolume layout
The external data disk SHALL be formatted as `btrfs` containing four active subvolumes (`containers`, `downloads`, `shares`, and `logs`) plus a `.snapshots` subvolume. It SHALL mount at `/mnt/data` with `compress=zstd`, `noatime`, `nosuid`, and `nodev`, exposing each subvolume at its fixed directory path beneath `/mnt/data`.

#### Scenario: Check mounts
- **WHEN** an initialized data disk is attached and the router boots
- **THEN** the filesystem mounts at its fixed root with `compress=zstd`, `noatime`, `nosuid`, and `nodev`, and all four subvolumes appear at their fixed subpaths

### Requirement: Data disk identified by UUID
The data disk SHALL be matched and mounted strictly by filesystem UUID regardless of physical USB port or `/dev/sd*` enumeration order. Any storage device whose UUID differs from the configured data-disk UUID MUST NOT mount onto data-disk paths.

#### Scenario: Move to another USB port
- **WHEN** the data disk moves to a different physical USB port across a reboot
- **THEN** every subvolume mounts cleanly at its fixed path

#### Scenario: Insert another disk
- **WHEN** an unrelated USB drive carrying a different filesystem UUID is plugged in
- **THEN** it is not mounted onto any data-disk mount point

### Requirement: A set-up that fails leaves nothing behind
If data-disk initialization fails mid-operation, cleanup SHALL unmount the target device, remove any transient mount directories in RAM, and leave UCI unconfigured so initialization can be retried immediately without rebooting.

#### Scenario: Set-up that fails halfway
- **WHEN** subvolume creation fails mid-way while initializing a USB disk
- **THEN** the command exits nonzero, leaves the disk unmounted with zero leftover in-memory mount directories, and writes no data-disk UUID into configuration

### Requirement: Dependent services wait for the mount
Data-disk-dependent services (containers, SMB file sharing, and downloads) SHALL start strictly after their backing subvolume mounts become active and restart automatically when remounted. Whenever the data disk is unmounted—whether delayed at boot or hot-unplugged during operation—writes targeting its mount tree MUST NOT land on the internal boot disk's root overlay.

#### Scenario: Data disk mounts late
- **WHEN** the USB data disk enumerates and mounts 30 seconds after userspace init completes
- **THEN** container and file-sharing services remain stopped until mounting finishes and write zero bytes onto the internal boot disk

#### Scenario: Data disk removed while in use
- **WHEN** an active data disk is hot-unplugged while services are running and later plugged back in
- **THEN** no writes fall through onto the internal boot disk while unmounted, and remounting restores every subvolume at its fixed path

### Requirement: Degraded mode without the data disk
When the data disk is absent, data-disk-dependent services SHALL remain inactive while core router functions—routing, firewall, NAT, DNS, transparent proxy, VPNs, and post-boot health verification—continue operating normally.

#### Scenario: Boot without the data disk
- **WHEN** the router boots with no USB data disk attached
- **THEN** LAN clients have full internet connectivity, container and file-sharing services remain stopped, and `orbyt-healthcheck` passes

### Requirement: Persistent logs on the data disk
While the data disk is mounted, system logs SHALL stream continuously into the `logs` subvolume with size-capped log rotation, while keeping a fixed `1 MiB` ring buffer in RAM regardless of on-disk rotation limits. Persistent logs MUST NOT be written to the internal boot disk.

#### Scenario: View logs after reboot
- **WHEN** the router logs activity onto the mounted data disk and subsequently reboots
- **THEN** pre-reboot log files remain preserved inside the `logs` subvolume

#### Scenario: The log kept in memory
- **WHEN** `logd` runs with persistent logging active on the data disk
- **THEN** the in-memory `logread` ring buffer size remains `1 MiB`

#### Scenario: The data disk back after a removal
- **WHEN** the data disk is unplugged and immediately re-inserted before hotplug handlers finish processing removal
- **THEN** hotplug teardown and remount serialize cleanly and system logs resume writing to the `logs` subvolume

### Requirement: Periodic read-only snapshots
A daily scheduled job SHALL create timestamped read-only `btrfs` snapshots of `containers` and `shares` under `.snapshots`, logging outcomes to syslog and retaining strictly the 7 most recent snapshot days per subvolume (counted by distinct days with snapshots rather than calendar age). Administrators SHALL also be able to trigger on-demand snapshots via CLI and restore individual files directly from read-only snapshot trees.

#### Scenario: Expired snapshots are pruned
- **WHEN** daily snapshots have run across more than 8 active days
- **THEN** `.snapshots` retains strictly the 7 most recent daily snapshots for `containers` and `shares` alike

#### Scenario: Snapshots after a long time off
- **WHEN** the router runs for 7 days, powers off for 10 days, and executes one daily snapshot job after powering back on
- **THEN** `.snapshots` retains the new day's snapshot plus the 6 most recent pre-shutdown snapshots for each subvolume

#### Scenario: Daily job that fails
- **WHEN** the scheduled daily snapshot job encounters an error
- **THEN** the failure reason is recorded in syslog

#### Scenario: Manual snapshot
- **WHEN** an administrator runs the manual snapshot command
- **THEN** new read-only timestamped snapshots appear under `.snapshots`

#### Scenario: Restore a file from a snapshot
- **WHEN** a file inside `shares` is deleted after a snapshot and copied back from the read-only `.snapshots` tree
- **THEN** the restored file matches its exact pre-deletion contents

### Requirement: Pruning leaves other snapshots alone
Pruning SHALL count and delete only snapshots of `containers` and `shares` named by the UTC time the snapshot command gives them, and SHALL leave everything else under `.snapshots` in place.

#### Scenario: A snapshot an administrator took under a name of their own
- **WHEN** an administrator keeps a snapshot under a name of their own beside more than 7 days of daily snapshots, and pruning runs
- **THEN** their snapshot stays, and the 7 most recent days of daily snapshots stay beside it

### Requirement: The proxy's state follows the data disk
The active proxy backend SHALL store its runtime data directory (`honk` state DB and geodata; `sing-box` cache DB) on the data disk whenever it is mounted and takes writes, falling back to `tmpfs` RAM otherwise and never touching the boot disk. Mounting or unmounting the data disk SHALL restart a running proxy backend onto the updated storage path, while respecting any explicit `stop` issued before, during, or after hotplug transitions.

#### Scenario: Boot without the data disk
- **WHEN** the router boots without a data disk while the transparent proxy is enabled
- **THEN** the proxy runs normally using `tmpfs` RAM for state and writes nothing to the internal boot disk

#### Scenario: Data disk mounted and unmounted
- **WHEN** the data disk is hot-mounted while the proxy runs, subsequently unmounted, and mounted a second time
- **THEN** the proxy backend migrates its state directory onto the data disk, back to RAM, and back onto the data disk with zero boot-disk writes

#### Scenario: Proxy stopped as the data disk goes
- **WHEN** the data disk unmounts while the proxy runs and an administrator stops the proxy before hotplug restart completes
- **THEN** the proxy backend remains stopped rather than being restarted by the hotplug event

#### Scenario: Data disk that takes no writes
- **WHEN** an enabled proxy backend restarts while the mounted data disk refuses writes, and reloads after the disk accepts them again
- **THEN** the backend first runs normally with its state in RAM, then with its state on the data disk

### Requirement: A starting proxy follows the data disk
A proxy backend that is still starting SHALL react to a mount or an unmount of the data disk as a running one does, and SHALL choose its state directory anew when the disk takes it away meanwhile.

#### Scenario: Data disk gone for a moment as the proxy starts
- **WHEN** the data disk drops out and remounts at once while the proxy backend starts
- **THEN** the backend ends up running with its state on the mounted data disk

### Requirement: The containers follow the data disk
Unmounting or unplugging the data disk at runtime SHALL immediately terminate all running containers and purge transient runtime state from RAM. Re-attaching and mounting the disk SHALL start all declared Pods cleanly without requiring a router reboot—even if the prior unplug interrupted Pod startup mid-allocation.

#### Scenario: Data disk pulled out while a Pod runs
- **WHEN** the data disk is hot-unplugged while a declared Pod is serving traffic and plugged back in later
- **THEN** all Pod containers terminate while unplugged and restart automatically serving disk-backed volumes once re-attached

#### Scenario: Data disk pulled out while a Pod starts
- **WHEN** the data disk is unplugged mid-startup after Podman allocates a Pod IP but before persisting state to disk, and is then re-attached
- **THEN** stale runtime state clears and the Pod starts cleanly serving its files once the disk remounts

### Requirement: The data disk in the web interface
LuCI's Data disk page SHALL display mount state, device identity/UUID, capacity/usage metrics, and per-subvolume snapshots, offering on-demand snapshot creation matching the CLI tool. It SHALL also list attached USB block devices and allow formatting a blank disk (requiring device-name confirmation) or adopting an existing Orbyt `btrfs` data disk, serialized to one disk operation at a time.

#### Scenario: The data disk's page
- **WHEN** an authenticated administrator opens the LuCI Data disk page with a mounted data disk
- **THEN** it displays the mounted disk's UUID, total/used capacity, and existing subvolume snapshots

#### Scenario: A snapshot from the page
- **WHEN** an administrator triggers a snapshot from the LuCI Data disk page
- **THEN** fresh read-only snapshots of `containers` and `shares` appear in the page's snapshot list

#### Scenario: A disk set up from the page
- **WHEN** an administrator formats an unconfigured USB drive from LuCI by typing its exact device name to confirm
- **THEN** the drive is formatted with Orbyt's `btrfs` subvolumes, configured by UUID, and mounted as the data disk

#### Scenario: A wrong name typed
- **WHEN** a disk format request supplies a confirmation device name that does not match the target USB disk
- **THEN** the operation is rejected before modifying the disk

#### Scenario: An existing data disk taken in
- **WHEN** an administrator adopts a USB drive already holding an Orbyt `btrfs` data-disk layout on a router with no configured data disk
- **THEN** the router records the drive's UUID and mounts it with all existing subvolume contents preserved

#### Scenario: A set-up while another runs
- **WHEN** a second format or adopt operation is requested via LuCI or CLI while one is already in flight
- **THEN** the concurrent request is rejected without touching the target disk
