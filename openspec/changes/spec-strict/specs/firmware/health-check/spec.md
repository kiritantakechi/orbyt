# Spec Delta

## REMOVED Requirements

### Requirement: Result handling by trial boot state
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "A result handled by the trial boot state", "Time limits on a steady clock", "No reboot for an environment out of reach" and "Only the slot the checks began on confirmed", below, hold its text and its scenarios between them.

## ADDED Requirements

### Requirement: A result handled by the trial boot state
If the system is in the trial boot state (`upgrade_available` is 1):
- when the checks pass within the total time limit, the health check SHALL reset `bootcount` to zero and clear `upgrade_available` to 0, which confirms the current slot;
- when the checks fail or exceed the total time limit, the health check SHALL reboot the device.

If the system is already confirmed, a failed check SHALL only record the result and MUST NOT reboot.

#### Scenario: Check passes during trial boot
- **WHEN** the health check passes in the trial boot state
- **THEN** `upgrade_available` becomes 0, `bootcount` becomes 0, and all later reboots keep using this slot

#### Scenario: Check fails during trial boot
- **WHEN** the health check fails in the trial boot state
- **THEN** the device reboots

#### Scenario: Check fails on a confirmed system
- **WHEN** the system is already confirmed and the health check fails
- **THEN** the failure is recorded, and the device does not reboot

### Requirement: Time limits on a steady clock
The health check's time limits SHALL run on a clock that setting the time of day does not move, as NTP or an administrator does during a boot.

#### Scenario: Clock set during a trial boot
- **WHEN** the time of day is set forward by a day while a trial boot's checks are still failing, and they pass within the total time limit
- **THEN** the slot is confirmed, and the device does not reboot

### Requirement: No reboot for an environment out of reach
The health check SHALL tell a U-Boot environment it cannot read from one that is not in the trial boot state: an environment it cannot read SHALL be a failed check of its own, and the device MUST NOT reboot for it. When the checks pass but the confirmation cannot be written, the result SHALL be a failure that names the confirmation, the slot SHALL stay in the trial boot state, and the device MUST NOT reboot.

#### Scenario: Environment that cannot be read
- **WHEN** the U-Boot environment cannot be read while the health check runs in the trial boot state
- **THEN** the result is a failure that names the environment, nothing is written to the environment, and the device does not reboot

#### Scenario: Confirmation that cannot be written
- **WHEN** the checks pass in the trial boot state but writing the U-Boot environment fails
- **THEN** the result is a failure that names the confirmation, `upgrade_available` stays 1, no log line says the slot is confirmed, and the device does not reboot

### Requirement: Only the slot the checks began on confirmed
The health check SHALL confirm only an environment that, read again just before the confirmation, still names the slot it named when the checks began, in the trial boot state. One changed by then, as a manual switch changes it, MUST be left as it is, and the health check SHALL log that it left the switch in place.

#### Scenario: A switch written during the checks
- **WHEN** the other slot is made the trial slot while a trial boot's checks are still failing, and they then pass
- **THEN** the environment still names the other slot on trial, the running slot is not confirmed, and the device does not reboot
