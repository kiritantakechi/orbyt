# Spec Delta

## MODIFIED Requirements

### Requirement: Config migration
When config is preserved (the default), the current system's config backup SHALL be placed where the new slot can read it on first boot, and restored on that first boot; it SHALL stay there until its copy is on the new slot's disk. When the user chooses not to preserve config, the new slot SHALL boot with the factory default config. The image's defaults SHALL NOT undo what a preserved configuration changed of them, a service turned off included.

#### Scenario: Config-preserving upgrade
- **WHEN** an upgrade runs the default way, with a service of the image turned off, and boots into the new slot
- **THEN** the new system's config matches the config from before the upgrade, and the service is still off

#### Scenario: Upgrade without preserving config
- **WHEN** an upgrade runs with config preservation turned off
- **THEN** the new slot boots with the factory default config
