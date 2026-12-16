# Spec Delta

## MODIFIED Requirements

### Requirement: Persistent logs on the data disk
System logs SHALL be written continuously to `@logs` while the data disk is available, and SHALL rotate when they reach the size limit. The boot disk MUST NOT hold persistent logs. The log daemon SHALL keep 1 MiB of the logs in memory, whatever their size limit.

#### Scenario: View logs after reboot
- **WHEN** the system runs for a while and then reboots
- **THEN** the logs from before the reboot are still kept in `@logs`

#### Scenario: The log kept in memory
- **WHEN** the system runs with its logs on the data disk
- **THEN** the log daemon's buffer in memory is 1 MiB

#### Scenario: The data disk back after a removal
- **WHEN** the data disk is pulled out while the system runs and plugged in again, before the services have acted on its removal
- **THEN** once they have acted on its removal and its return, the system's log is written to `@logs` again
