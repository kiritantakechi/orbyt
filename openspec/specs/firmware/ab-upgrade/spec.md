# firmware/ab-upgrade Specification

## Purpose
Defines how an upgrade replaces the system: it checks the image before it writes anything, writes only the slot that is not running, and boots that slot on trial; nothing that goes wrong during an upgrade affects the running system.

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

### Requirement: Trial boot after a successful write
After a successful write, the upgrade SHALL point `boot_slot` at the new slot, set `upgrade_available` to 1 and `bootcount` to 0, and then reboot. The new slot SHALL become the long-term slot only after the health check confirms it. When the configuration is preserved, it SHALL be in the new slot before the upgrade points `boot_slot` at it.

#### Scenario: Reboot after upgrade
- **WHEN** the upgrade finishes writing
- **THEN** the device reboots into the new slot in the trial boot state

#### Scenario: Configuration in place before the switch
- **WHEN** a config-preserving upgrade has pointed `boot_slot` at the new slot
- **THEN** the new slot's boot partition already holds the configuration backup

### Requirement: The running slot booted again after a failed write
Before its first write, an upgrade SHALL make the running slot the confirmed boot slot in the U-Boot environment, which may name the inactive one, and MUST NOT write a slot when it cannot. A write that fails anywhere, a slot's boot or root partition, its overlay or the preserved configuration, or that a power cut ends, MUST leave the environment so, and the device boots the running slot again.

#### Scenario: Write that fails
- **WHEN** the U-Boot environment names the inactive slot, which did not boot, and an upgrade image's root member cannot be read to its end while the upgrade writes that slot
- **THEN** the upgrade reports the failure, `boot_slot` names the running slot with `upgrade_available` and `bootcount` at 0, and the device boots the slot it ran before

#### Scenario: Environment that cannot be written
- **WHEN** the U-Boot environment cannot be written as an upgrade is about to write the inactive slot
- **THEN** the upgrade reports the failure, and the inactive slot is unchanged

### Requirement: Reject mismatched images
An upgrade MUST reject an image whose metadata does not match this device, and MUST reject any file that is not a single-slot upgrade image.

#### Scenario: Image for another device
- **WHEN** an upgrade is run with an image built for another device
- **THEN** the upgrade is rejected and neither slot is written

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

### Requirement: No forcing past the image signature
An upgrade image without a valid signature of a key the system trusts SHALL be refused also when the upgrade is forced (`sysupgrade -F`, the web interface's forced upgrade): the image check SHALL report it as one that cannot be forced.

#### Scenario: A forced upgrade with an unsigned image
- **WHEN** `sysupgrade -F` is run with an upgrade image whose signature was removed
- **THEN** the upgrade is refused, naming the missing signature, and neither slot is written
