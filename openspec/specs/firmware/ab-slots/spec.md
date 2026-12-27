# firmware/ab-slots Specification

## Purpose

Defines what each slot keeps of its own and what an upgrade brings into the new one, a fresh overlay with the preserved configuration or the factory defaults, and how an administrator sees the slots and switches between them, with a command or in the web interface.

## Requirements

### Requirement: New slot starts with a fresh overlay
After the new system is written, the inactive slot's existing overlay SHALL be discarded, and on its first boot the new system SHALL create a fresh overlay that contains only the migrated config.

#### Scenario: Leftover file in the old overlay
- **WHEN** slot B's existing overlay contains a user file, and an upgrade then runs and boots into slot B
- **THEN** the file does not exist in the new system

### Requirement: Config migration
When config is preserved (the default), the current system's config backup SHALL be placed where the new slot can read it on first boot, and restored on that first boot; it SHALL stay there until its copy is on the new slot's disk. When the user chooses not to preserve config, the new slot SHALL boot with the factory default config. The image's defaults SHALL NOT undo what a preserved configuration changed of them, a service turned off included.

#### Scenario: Config-preserving upgrade
- **WHEN** an upgrade runs the default way, with a service of the image turned off, and boots into the new slot
- **THEN** the new system's config matches the config from before the upgrade, and the service is still off

#### Scenario: Upgrade without preserving config
- **WHEN** an upgrade runs with config preservation turned off
- **THEN** the new slot boots with the factory default config

### Requirement: Manual slot switch
An administrator SHALL be able to switch to the other slot manually, for example to go back to the previous version. After the switch, that slot boots in the trial boot state.

#### Scenario: Manually roll back to the previous version
- **WHEN** an administrator runs the switch command on slot B
- **THEN** the device reboots into slot A in the trial boot state, and the slot is confirmed after it passes the health check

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
