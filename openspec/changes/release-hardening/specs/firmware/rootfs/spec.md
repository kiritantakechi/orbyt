# Spec Delta

## ADDED Requirements

### Requirement: A full writable layer keeps its settings
The firmware SHALL withhold 4 MiB of the writable layer from every writer, `root` included, from each boot on, so that the next boot can always mount it. A UCI commit that finds no room SHALL fail and leave the previous configuration file whole.

#### Scenario: A change and a reboot on a full disk
- **WHEN** a file fills the writable layer, an administrator commits a changed setting, and the router reboots
- **THEN** the commit fails with the configuration file unchanged, and the router boots with its own settings from the persistent `/overlay`
