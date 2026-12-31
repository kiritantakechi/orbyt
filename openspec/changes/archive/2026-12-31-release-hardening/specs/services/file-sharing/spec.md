# Spec Delta

## ADDED Requirements

### Requirement: Shares follow a disk that drops out
An unmount of the data disk SHALL restart `ksmbd`, also when the disk is mounted again before the service has reacted, so no client goes on writing to the mount that is gone. Open SMB sessions end with that restart.

#### Scenario: Data disk gone for a moment
- **WHEN** the data disk drops out and remounts at once while a LAN client keeps its SMB connection open, and a client then writes to the share
- **THEN** the write lands on the mounted data disk
