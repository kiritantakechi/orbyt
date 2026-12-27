# firmware/ab-upgrade Specification

## Purpose
Define safe single-slot A/B firmware upgrades: validate signatures and target metadata before writing, modify strictly the inactive slot, stage configuration atomically, and enter trial boot so mid-upgrade failures or power cuts never disrupt the running slot.

## Requirements

### Requirement: Write only the inactive slot
An upgrade SHALL write exclusively to the inactive slot's boot and root partitions and MUST NOT modify the running slot, U-Boot binaries, or the MBR partition table. While the running slot is still unconfirmed in trial mode (`upgrade_available=1`), the inactive slot serves as the rollback target; any upgrade attempt MUST abort before writing and report that the running slot is still on trial.

#### Scenario: Upgrade from slot A
- **WHEN** a firmware upgrade executes while the router is running on confirmed slot A
- **THEN** only `boot-B` and `root-B` change, while the checksums of `boot-A`, `root-A`, and the bootloader region remain identical

#### Scenario: Power loss mid-upgrade
- **WHEN** power is cut mid-write while updating the inactive slot
- **THEN** restoring power boots the router normally from the untouched active slot

#### Scenario: Upgrade during a trial boot
- **WHEN** an upgrade is attempted while the active slot is still in trial mode
- **THEN** the command aborts reporting that the active slot is on trial and leaves both slots and the U-Boot environment unchanged

### Requirement: Trial boot after a successful write
Once inactive-slot flashing succeeds (and any preserved configuration archive is already written into the target slot's boot partition), the upgrade SHALL update the U-Boot environment to point `boot_slot` at the updated slot with `upgrade_available=1` and `bootcount=0`, then reboot. Permanent slot confirmation SHALL wait until post-boot health checks pass.

#### Scenario: Reboot after upgrade
- **WHEN** inactive-slot flashing and environment updates complete
- **THEN** the router reboots into the updated slot in trial mode

#### Scenario: Configuration in place before the switch
- **WHEN** a config-preserving upgrade updates `boot_slot` to the newly flashed slot
- **THEN** the preserved configuration backup archive is already committed on the target slot's boot partition

### Requirement: The running slot booted again after a failed write
Before modifying the inactive slot, the upgrade SHALL record the currently running slot as the confirmed `boot_slot` (`upgrade_available=0`, `bootcount=0`) in the U-Boot environment—recovering cleanly if the environment previously pointed at an unbootable slot—and MUST abort without writing partitions if that environment update fails. Any subsequent write failure (boot, root, overlay reset, or config staging) or power loss MUST leave the running slot selected for next boot.

#### Scenario: Write that fails
- **WHEN** the U-Boot environment previously named an unbootable inactive slot and flashing that slot fails mid-stream on a truncated rootfs payload
- **THEN** the upgrade exits with an error, `boot_slot` remains pinned to the running slot with `upgrade_available=0` and `bootcount=0`, and rebooting returns to the running slot

#### Scenario: Environment that cannot be written
- **WHEN** updating the U-Boot environment fails during pre-write preparation
- **THEN** the upgrade aborts immediately with an error and leaves the inactive slot untouched

### Requirement: Reject mismatched images
Upgrade validation MUST reject any firmware image whose embedded board/device metadata mismatches the running router, as well as any file that is not a valid single-slot upgrade archive.

#### Scenario: Image for another device
- **WHEN** `sysupgrade` runs against a single-slot upgrade image built for a different board
- **THEN** validation rejects the image and writes nothing to either slot

### Requirement: The system stays responsive while it checks an image
During upgrade-image verification (including cryptographic hashing and unpacking checks), the router SHALL continue servicing hardware/procd watchdogs and concurrent RPC/HTTP requests regardless of verification duration, returning the validation outcome once checks complete.

#### Scenario: A validation slower than the watchdog
- **WHEN** upgrade-image validation runs longer than the watchdog timeout interval
- **THEN** the watchdog does not reset the router, concurrent requests continue receiving responses, and the validation call returns normally upon completion

### Requirement: The platform hands the upgrade to the A/B slots
OpenWrt platform `sysupgrade` hooks (image verification, slot flashing, and config archive transfer) SHALL dispatch explicitly to the A/B upgrade implementation independent of lexical hook-file sourcing order under `/lib/upgrade/`, enforcing device metadata checks and single-slot writes regardless of script filenames.

#### Scenario: The A/B upgrade's file read first
- **WHEN** the A/B upgrade hook script is renamed to sort lexically ahead of all other `/lib/upgrade/` scripts and upgrades are attempted first with a valid image and then with a wrong-board image
- **THEN** the valid image flashes strictly to the inactive slot while the wrong-board image is rejected before writing anything

### Requirement: No forcing past the image signature
An upgrade image lacking a valid signature from a trusted release key MUST be rejected even when force mode is requested (`sysupgrade -F` or LuCI's force-upgrade option), with image validation marking signature failures as non-forceable (`allow_backup` / `forceable = false`).

#### Scenario: A forced upgrade with an unsigned image
- **WHEN** `sysupgrade -F` is invoked on an upgrade image stripped of its `usign` signature
- **THEN** validation refuses the forced upgrade naming the missing signature and writes nothing to either slot
