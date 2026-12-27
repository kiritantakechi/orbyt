# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: A set-up that fails leaves nothing behind
A set-up of the data disk that fails SHALL leave the disk unmounted and nothing of its own in memory, and SHALL NOT name the disk as the data disk, so that it can be set up again without a reboot.

#### Scenario: Set-up that fails halfway
- **WHEN** a subvolume cannot be made while a USB disk is set up as the data disk
- **THEN** the set-up fails, the disk is mounted nowhere, no directory of the set-up's is left in memory, and the disk is not named as the data disk
