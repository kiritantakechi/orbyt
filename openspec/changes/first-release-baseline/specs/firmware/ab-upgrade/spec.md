# Spec Delta

## MODIFIED Requirements

### Requirement: Config migration
When config is preserved (the default), the current system's config backup SHALL be placed where the new slot can read it on first boot, and restored on that first boot. When the user chooses not to preserve config, the new slot SHALL boot with the factory default config. Defaults of the image that a preserved configuration has taken once SHALL NOT be set over it again.

#### Scenario: Config-preserving upgrade
- **WHEN** an upgrade runs the default way and boots into the new slot
- **THEN** the new system's config matches the config from before the upgrade

#### Scenario: Upgrade without preserving config
- **WHEN** an upgrade runs with config preservation turned off
- **THEN** the new slot boots with the factory default config
