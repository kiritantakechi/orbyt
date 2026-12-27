# firmware/health-check Specification

## Purpose
Defines what counts as "the new system booted successfully": on success, confirm the current slot; on failure during a trial boot, reboot so the bootloader's count advances and eventually triggers a rollback.

## Requirements

### Requirement: Built-in checks
After boot, the health check SHALL pass only while:
- userspace has started, and the settings are kept on a disk, not in memory;
- the LAN is up with an address;
- the firewall's ruleset is loaded;
- DNS, SSH and the web interface listen on the LAN address, on a port their configuration names;
- every registered component check passes.

What an administrator turned off MUST NOT fail it, and WAN state MUST NOT be a criterion.

#### Scenario: WAN down, everything else healthy
- **WHEN** PPPoE cannot connect during a trial boot, and every other check is healthy
- **THEN** the health check reports success

#### Scenario: The proxy on without a WAN
- **WHEN** the router has no WAN, and the proxy is on with a rule for a list that was never fetched
- **THEN** the health check reports success

#### Scenario: Web server not up
- **WHEN** uhttpd never listens on the LAN address within the check time limit
- **THEN** the health check reports failure

#### Scenario: Web server on ports of its configuration
- **WHEN** the web server's configuration moves it from ports 80 and 443 to others, and it listens on those and on no port 80
- **THEN** the health check reports success

#### Scenario: DNS server not up
- **WHEN** dnsmasq never listens on the LAN address within the check time limit
- **THEN** the health check reports a failure that names DNS

#### Scenario: Firewall not loaded
- **WHEN** the firewall starts at boot, and its ruleset is not loaded within the check time limit
- **THEN** the health check reports a failure that names the firewall

#### Scenario: Settings kept in memory
- **WHEN** the system runs with an overlay in memory, as it does when the one on its disk cannot be mounted, or cannot become the root
- **THEN** the health check reports a failure that names the overlay

#### Scenario: Services turned off
- **WHEN** an administrator has kept dnsmasq from starting at boot and turned the web interface off in its configuration, and neither runs
- **THEN** the health check reports success

### Requirement: Components can register checks
Other components SHALL be able to register additional checks by installing a check program into a well-known directory. Each check returns "pass" or "fail". If any check fails, or does not return within the per-check time limit, the overall result MUST be failure.

#### Scenario: Registered check fails
- **WHEN** a check registered by a component returns failure
- **THEN** the health check reports failure, and the result names the failed check

#### Scenario: Check times out
- **WHEN** a check does not return within the per-check time limit
- **THEN** that check counts as failed, and the overall result is failure

### Requirement: Checks ask for no module
A registered check, and each proxy backend's test of its datapath, on which the release sync waits, SHALL look a network device up only once it exists: the kernel MUST NOT be asked to load a module for a device that is not there, as it is when a device is asked for by a name no device has.

#### Scenario: The WAN not there
- **WHEN** every registered check and each backend's test of its datapath run while the WAN has no device
- **THEN** none of them asks the kernel for a module of a device's name

### Requirement: A result handled by the trial boot state
If the system is in the trial boot state (`upgrade_available` is 1):
- when the checks pass within the total time limit, the health check SHALL reset `bootcount` to zero and clear `upgrade_available` to 0, which confirms the current slot;
- when the checks fail or exceed the total time limit, the health check SHALL reboot the device.

If the system is already confirmed, a failed check SHALL only record the result and MUST NOT reboot.

#### Scenario: Check passes during trial boot
- **WHEN** the health check passes in the trial boot state
- **THEN** `upgrade_available` becomes 0, `bootcount` becomes 0, and all later reboots keep using this slot

#### Scenario: Check fails during trial boot
- **WHEN** the health check fails in the trial boot state
- **THEN** the device reboots

#### Scenario: Check fails on a confirmed system
- **WHEN** the system is already confirmed and the health check fails
- **THEN** the failure is recorded, and the device does not reboot

### Requirement: Time limits on a steady clock
The health check's time limits SHALL run on a clock that setting the time of day does not move, as NTP or an administrator does during a boot.

#### Scenario: Clock set during a trial boot
- **WHEN** the time of day is set forward by a day while a trial boot's checks are still failing, and they pass within the total time limit
- **THEN** the slot is confirmed, and the device does not reboot

### Requirement: No reboot for an environment out of reach
The health check SHALL tell a U-Boot environment it cannot read from one that is not in the trial boot state: an environment it cannot read SHALL be a failed check of its own, and the device MUST NOT reboot for it. When the checks pass but the confirmation cannot be written, the result SHALL be a failure that names the confirmation, the slot SHALL stay in the trial boot state, and the device MUST NOT reboot.

#### Scenario: Environment that cannot be read
- **WHEN** the U-Boot environment cannot be read while the health check runs in the trial boot state
- **THEN** the result is a failure that names the environment, nothing is written to the environment, and the device does not reboot

#### Scenario: Confirmation that cannot be written
- **WHEN** the checks pass in the trial boot state but writing the U-Boot environment fails
- **THEN** the result is a failure that names the confirmation, `upgrade_available` stays 1, no log line says the slot is confirmed, and the device does not reboot

### Requirement: Only the slot the checks began on confirmed
The health check SHALL confirm only an environment that, read again just before the confirmation, still names the slot it named when the checks began, in the trial boot state. One changed by then, as a manual switch changes it, MUST be left as it is, and the health check SHALL log that it left the switch in place.

#### Scenario: A switch written during the checks
- **WHEN** the other slot is made the trial slot while a trial boot's checks are still failing, and they then pass
- **THEN** the environment still names the other slot on trial, the running slot is not confirmed, and the device does not reboot

### Requirement: Slot status query
An administrator SHALL be able to run one command to see the current slot, whether it is confirmed, the result of the most recent health check, and the failed checks. When the current slot runs because the one the bootloader tries first did not boot, the command and the system log SHALL say so and name that slot. The U-Boot environment SHALL stay as it is, so that the next start tries that slot again.

#### Scenario: Query status
- **WHEN** an administrator runs the slot status command
- **THEN** the output shows the current slot (a or b), whether it is confirmed, and the time and result of the most recent check, plus the failed checks on failure

#### Scenario: The slot tried first did not boot
- **WHEN** the U-Boot environment names one slot, confirmed, the other one runs, and the health check passes
- **THEN** the slot status command, the web interface and the system log say that the slot the environment names did not boot, and the environment still names it

### Requirement: The trial watchdog starts first
The trial boot's deadline SHALL be armed by the image's first boot script, before any other boot script can run. The health check MUST NOT rely on the order in which the other boot scripts start: each of its checks waits for its own condition, within its time limit.

#### Scenario: The image's boot scripts
- **WHEN** the boot scripts the image enables are listed in the order the system starts them
- **THEN** the trial watchdog's script is the first of them

#### Scenario: A service that starts after the health check
- **WHEN** a service whose check is registered starts after the health check has begun
- **THEN** the check passes once the service is up, within the check's time limit, and the trial is confirmed
