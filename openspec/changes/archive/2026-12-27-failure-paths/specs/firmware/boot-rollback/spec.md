# Spec Delta

## ADDED Requirements

### Requirement: An oops restarts the device
Once the system has set its kernel parameters at boot, a kernel oops SHALL be a kernel panic, so that the device reboots instead of running on without the task that the oops ended and with the locks it held. An oops before that, which a driver may survive as it probes, MUST NOT keep a board from booting.

#### Scenario: Kernel parameters of a running system
- **WHEN** the system has booted
- **THEN** the kernel panics on an oops, and reboots within 10 seconds of a panic
