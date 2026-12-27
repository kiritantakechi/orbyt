# Spec Delta

## MODIFIED Requirements

### Requirement: Checks ask for no module
A registered check, and each proxy backend's test of its datapath, on which the release sync waits, SHALL look a network device up only once it exists: the kernel MUST NOT be asked to load a module for a device that is not there, as it is when a device is asked for by a name no device has.

#### Scenario: The WAN not there
- **WHEN** every registered check and each backend's test of its datapath run while the WAN has no device
- **THEN** none of them asks the kernel for a module of a device's name
