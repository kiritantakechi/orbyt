# Spec Delta

## ADDED Requirements

### Requirement: The slots in the web interface
The web interface SHALL show the slots as the slot status command does: the current slot, whether it is confirmed or on trial, and the most recent health check with its failed checks. It SHALL offer the manual switch, which then behaves as the switch command does, while it can read the U-Boot environment, and the health check's time limits and the trial's deadline as settings.

#### Scenario: The slots' page
- **WHEN** a logged-in administrator opens the slots' page
- **THEN** it shows what the slot status command shows

#### Scenario: Switch from the page
- **WHEN** the administrator switches slot from the page and confirms it
- **THEN** the device reboots into the other slot in the trial boot state

#### Scenario: No switch without the environment
- **WHEN** a switch of slot is asked for, from the page or with the switch command, while the U-Boot environment cannot be read
- **THEN** it is refused before anything is written, the page saying why, and the device does not reboot
