# Spec Delta

## ADDED Requirements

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
