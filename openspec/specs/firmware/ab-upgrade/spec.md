# firmware/ab-upgrade Specification

## Purpose
Defines that an upgrade writes only the slot that is not currently running and carries the config over to the new slot; nothing that goes wrong during an upgrade affects the running system.

## Requirements

### Requirement: Write only the inactive slot
An upgrade SHALL write only the inactive slot's boot and root partitions. An upgrade MUST NOT modify the active slot, the U-Boot area, or the partition table. While the running slot is in the trial boot state, the inactive slot is the one a rollback returns to: an upgrade MUST then refuse before it writes anything, and say that the running slot is on trial.

#### Scenario: Upgrade from slot A
- **WHEN** an upgrade runs while the system is running on slot A
- **THEN** only the contents of boot-B and root-B change, and the checksums of boot-A, root-A, and the boot area match those from before the upgrade

#### Scenario: Power loss mid-upgrade
- **WHEN** power is lost while the inactive slot is being written
- **THEN** after power is restored, the device still boots normally from the original slot

#### Scenario: Upgrade during a trial boot
- **WHEN** an upgrade is started while the running slot is in the trial boot state
- **THEN** the upgrade refuses, saying that the running slot is on trial, and neither slot nor the U-Boot environment changes

### Requirement: New slot starts with a fresh overlay
After the new system is written, the inactive slot's existing overlay SHALL be discarded, and on its first boot the new system SHALL create a fresh overlay that contains only the migrated config.

#### Scenario: Leftover file in the old overlay
- **WHEN** slot B's existing overlay contains a user file, and an upgrade then runs and boots into slot B
- **THEN** the file does not exist in the new system

### Requirement: Config migration
When config is preserved (the default), the current system's config backup SHALL be placed where the new slot can read it on first boot, and restored on that first boot. When the user chooses not to preserve config, the new slot SHALL boot with the factory default config.

#### Scenario: Config-preserving upgrade
- **WHEN** an upgrade runs the default way and boots into the new slot
- **THEN** the new system's config matches the config from before the upgrade

#### Scenario: Upgrade without preserving config
- **WHEN** an upgrade runs with config preservation turned off
- **THEN** the new slot boots with the factory default config

### Requirement: Trial boot after a successful write
After a successful write, the upgrade SHALL point `boot_slot` at the new slot, set `upgrade_available` to 1 and `bootcount` to 0, and then reboot. The new slot SHALL become the long-term slot only after the health check confirms it. When the configuration is preserved, it SHALL be in the new slot before the upgrade points `boot_slot` at it.

#### Scenario: Reboot after upgrade
- **WHEN** the upgrade finishes writing
- **THEN** the device reboots into the new slot in the trial boot state

#### Scenario: Configuration in place before the switch
- **WHEN** a config-preserving upgrade has pointed `boot_slot` at the new slot
- **THEN** the new slot's boot partition already holds the configuration backup

### Requirement: The running slot booted again after a failed write
A write that fails anywhere, a slot's boot or root partition, its overlay or the preserved configuration, MUST leave the U-Boot environment as it was, so that the device boots the running slot again.

#### Scenario: Write that fails
- **WHEN** an upgrade image's root member cannot be read to its end while the upgrade writes the inactive slot
- **THEN** the upgrade reports the failure, `boot_slot`, `upgrade_available` and `bootcount` keep their values, and the device boots the slot it ran before

### Requirement: Reject mismatched images
An upgrade MUST reject an image whose metadata does not match this device, and MUST reject any file that is not a single-slot upgrade image.

#### Scenario: Image for another device
- **WHEN** an upgrade is run with an image built for another device
- **THEN** the upgrade is rejected and neither slot is written

### Requirement: Manual slot switch
An administrator SHALL be able to switch to the other slot manually, for example to go back to the previous version. After the switch, that slot boots in the trial boot state.

#### Scenario: Manually roll back to the previous version
- **WHEN** an administrator runs the switch command on slot B
- **THEN** the device reboots into slot A in the trial boot state, and the slot is confirmed after it passes the health check

### Requirement: The system stays responsive while it checks an image
While the system validates an upgrade image, it SHALL go on feeding its watchdog and answering its other requests, however long the validation takes, and SHALL answer the validation request once the validation has ended.

#### Scenario: A validation slower than the watchdog
- **WHEN** validating an upgrade image takes longer than the watchdog's timeout
- **THEN** the router is not reset, the system answers other requests meanwhile, and the validation request is answered with its result once the validation ends

### Requirement: The platform hands the upgrade to the A/B slots
The platform's upgrade steps (checking an image, writing it, carrying the configuration over) SHALL be handed to the A/B upgrade by name. Which definition of a step runs MUST NOT depend on the order in which the upgrade's files are read, and the upgrade's checks, the device metadata check among them, MUST hold whatever the files are named.

#### Scenario: The A/B upgrade's file read first
- **WHEN** the A/B upgrade's file is renamed so that it is read before every other upgrade file, and an upgrade runs with a valid upgrade image and then with an image for another device
- **THEN** the valid image is accepted and written to the inactive slot only, and the image for another device is rejected before anything is written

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

### Requirement: No forcing past the image signature
An upgrade image without a valid signature of a key the system trusts SHALL be refused also when the upgrade is forced (`sysupgrade -F`, the web interface's forced upgrade): the image check SHALL report it as one that cannot be forced.

#### Scenario: A forced upgrade with an unsigned image
- **WHEN** `sysupgrade -F` is run with an upgrade image whose signature was removed
- **THEN** the upgrade is refused, naming the missing signature, and neither slot is written
