# firmware/ab-slots Specification

## Purpose
Define per-slot overlay isolation, configuration migration across A/B upgrades, and administrative slot inspection and manual slot switching from both the CLI and the LuCI web interface.

## Requirements

### Requirement: New slot starts with a fresh overlay
Writing a firmware upgrade to the inactive slot SHALL discard any preexisting writable overlay in that slot so its first boot initializes a clean overlay containing solely migrated configuration (or factory defaults).

#### Scenario: Leftover file in the old overlay
- **WHEN** slot B's previous overlay holds an extra user file and an upgrade writes and boots into slot B
- **THEN** that leftover file is absent from the newly booted slot B filesystem

### Requirement: Config migration
During a config-preserving upgrade (the default), the active slot's sysupgrade configuration archive SHALL be staged into the target slot so it restores automatically on first boot and remains staged until committed to the new slot's persistent overlay. When configuration preservation is disabled, the target slot SHALL initialize with factory defaults. Image `uci-defaults` scripts MUST NOT overwrite preserved user settings, including services explicitly disabled by the user.

#### Scenario: Config-preserving upgrade
- **WHEN** a default config-preserving upgrade runs while a built-in service is disabled and reboots into the updated slot
- **THEN** the updated slot restores the pre-upgrade configuration and keeps that service disabled

#### Scenario: Upgrade without preserving config
- **WHEN** an upgrade runs with configuration preservation disabled
- **THEN** the newly booted slot starts with clean factory-default settings

### Requirement: Manual slot switch
Administrators SHALL have a CLI command to switch the active boot target to the alternate slot (for example, to revert manually to the prior firmware release), booting that alternate slot in trial mode (`upgrade_available=1`).

#### Scenario: Manually roll back to the previous version
- **WHEN** an administrator invokes the manual slot-switch command while running on slot B
- **THEN** the router reboots into slot A in trial mode and confirms slot A once post-boot health checks pass

### Requirement: The slots in the web interface
The LuCI slots view SHALL display the same state reported by the CLI slot-status command—active slot, confirmed versus trial state, and latest health-check outcome including any failed checks—alongside editable health-check timeouts and trial-boot deadline settings. Whenever the U-Boot environment is readable, the page SHALL expose a manual slot-switch action matching the CLI switch command.

#### Scenario: The slots' page
- **WHEN** an authenticated administrator opens the LuCI A/B slots page
- **THEN** it displays the exact slot state, confirmation status, and health-check summary reported by the CLI status command

#### Scenario: Switch from the page
- **WHEN** an administrator triggers and confirms a manual slot switch from the LuCI slots page
- **THEN** the router reboots into the alternate slot in trial mode

#### Scenario: No switch without the environment
- **WHEN** a manual slot switch is requested via LuCI or the CLI while the U-Boot environment cannot be read
- **THEN** the switch is rejected before writing anything, LuCI surfaces the error reason, and the router does not reboot
