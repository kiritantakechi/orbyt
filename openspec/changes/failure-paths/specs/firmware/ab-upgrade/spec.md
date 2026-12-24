# Spec Delta

## MODIFIED Requirements

### Requirement: The running slot booted again after a failed write
Before its first write, an upgrade SHALL make the running slot the confirmed boot slot in the U-Boot environment, which may name the inactive one, and MUST NOT write a slot when it cannot. A write that fails anywhere, a slot's boot or root partition, its overlay or the preserved configuration, or that a power cut ends, MUST leave the environment so, and the device boots the running slot again.

#### Scenario: Write that fails
- **WHEN** the U-Boot environment names the inactive slot, which did not boot, and an upgrade image's root member cannot be read to its end while the upgrade writes that slot
- **THEN** the upgrade reports the failure, `boot_slot` names the running slot with `upgrade_available` and `bootcount` at 0, and the device boots the slot it ran before

#### Scenario: Environment that cannot be written
- **WHEN** the U-Boot environment cannot be written as an upgrade is about to write the inactive slot
- **THEN** the upgrade reports the failure, and the inactive slot is unchanged
