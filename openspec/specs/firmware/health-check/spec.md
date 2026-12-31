# firmware/health-check Specification

## Purpose
Define post-boot health verification criteria and trial-slot confirmation: confirm the active slot once core services and registered component checks pass, or reboot during an unconfirmed trial boot so U-Boot's boot counter advances toward automatic rollback.

## Requirements

### Requirement: Built-in checks
Post-boot health checks SHALL pass only while:
- userspace is running with settings on a persistent disk overlay rather than `tmpfs`;
- the LAN interface is up with an IP address;
- the `fw4` ruleset, not its fallback, is loaded;
- enabled DNS, SSH, and web services listen on the LAN address at their configured ports;
- every registered component check passes.

Administrator-disabled services MUST NOT fail the check, and WAN state MUST NOT be required.

#### Scenario: WAN down, everything else healthy
- **WHEN** PPPoE fails to establish a WAN session during a trial boot while all local checks pass
- **THEN** the health check succeeds and confirms the slot

#### Scenario: The proxy on without a WAN
- **WHEN** the router has no WAN link while the transparent proxy is enabled with an unfetched remote rule list
- **THEN** the health check succeeds

#### Scenario: Web server not up
- **WHEN** `uhttpd` fails to bind the LAN address within the health-check timeout
- **THEN** the health check reports failure

#### Scenario: Web server on ports of its configuration
- **WHEN** `uhttpd` is configured on custom non-default ports instead of `80`/`443` and listens on those configured ports
- **THEN** the health check succeeds

#### Scenario: DNS server not up
- **WHEN** `dnsmasq` fails to bind the LAN address within the health-check timeout
- **THEN** the health check fails and names DNS in the failed-checks list

#### Scenario: Firewall not loaded
- **WHEN** `fw4` is enabled at boot but fails to load its nftables ruleset within the timeout
- **THEN** the health check fails and names the firewall in the failed-checks list

#### Scenario: Settings kept in memory
- **WHEN** the system falls back to a volatile `tmpfs` RAM overlay because the persistent disk overlay failed to mount
- **THEN** the health check fails and names the persistent overlay check

#### Scenario: Services turned off
- **WHEN** an administrator disables both `dnsmasq` boot startup and the web server in UCI configuration so neither listens
- **THEN** the health check skips those disabled services and reports success

#### Scenario: Firewall on its fallback
- **WHEN** nftables refuses the configured ruleset at the firewall's start and `fw4` loads its fallback
- **THEN** the health check fails and names the firewall in the failed-checks list

### Requirement: Components can register checks
Packages SHALL be able to register custom health checks by installing executable check scripts into a designated drop-in directory. Each script reports pass or fail; if any registered script fails or exceeds the per-check timeout, overall health verification MUST fail.

#### Scenario: Registered check fails
- **WHEN** a component-registered check script exits with failure
- **THEN** overall health verification fails and records that component check's name

#### Scenario: Check times out
- **WHEN** a registered check script hangs past the per-check time limit
- **THEN** the timed-out script is marked failed and overall health verification fails

### Requirement: Checks ask for no module
Registered health-check scripts and proxy-backend datapath readiness probes (awaited by `orbyt-sync`) SHALL inspect network interfaces only after verifying their existence in `sysfs`/netlink so probing missing interface names never triggers kernel `kmod` autoload requests (`request_module`) for nonexistent device names.

#### Scenario: The WAN not there
- **WHEN** all registered health checks and proxy datapath readiness probes run while no WAN network device exists
- **THEN** zero kernel module-load requests are triggered for interface names

### Requirement: A result handled by the trial boot state
When running in trial-boot mode (`upgrade_available=1`):
- if all checks pass within the overall timeout, the health check SHALL set `bootcount=0` and `upgrade_available=0` to confirm the running slot permanently;
- if checks fail or exceed the overall timeout, the health check SHALL trigger an immediate reboot.

On an already confirmed slot (`upgrade_available=0`), a failed check SHALL record the failure status without rebooting the router.

#### Scenario: Check passes during trial boot
- **WHEN** all health checks pass during a trial boot
- **THEN** `upgrade_available` and `bootcount` are cleared to `0`, confirming the active slot for subsequent reboots

#### Scenario: Check fails during trial boot
- **WHEN** health verification fails or times out during a trial boot
- **THEN** the router reboots so U-Boot advances `bootcount`

#### Scenario: Check fails on a confirmed system
- **WHEN** health verification fails on an already confirmed slot
- **THEN** the failure details are recorded for inspection and the router does not reboot

### Requirement: Time limits on a steady clock
All per-check and overall health-check timeouts SHALL be measured against a monotonic clock (`CLOCK_MONOTONIC`) unaffected by NTP synchronization or manual wall-clock jumps during boot.

#### Scenario: Clock set during a trial boot
- **WHEN** system wall-clock time jumps forward by 24 hours while trial-boot checks are retrying and checks pass within the true monotonic timeout
- **THEN** the trial slot is confirmed without premature timeout or reboot

### Requirement: No reboot for an environment out of reach
Health verification SHALL distinguish an unreadable U-Boot environment from a normal confirmed boot (`upgrade_available=0`): if the environment cannot be read, verification SHALL record an explicit environment-read failure and MUST NOT reboot. Likewise, if checks pass during a trial boot but writing confirmation to the U-Boot environment fails, verification SHALL record a confirmation-write failure, leave the slot unconfirmed, and MUST NOT trigger a reboot loop.

#### Scenario: Environment that cannot be read
- **WHEN** the U-Boot environment is unreadable while health verification runs during a trial boot
- **THEN** verification records an environment-read failure, writes nothing to storage, and does not reboot

#### Scenario: Confirmation that cannot be written
- **WHEN** all health checks pass during a trial boot but persisting confirmation to the U-Boot environment fails
- **THEN** verification records a confirmation-write failure, `upgrade_available` remains `1`, no confirmation message is logged, and the router does not reboot

### Requirement: Only the slot the checks began on confirmed
Immediately before writing slot confirmation, `orbyt-healthcheck` SHALL re-read the U-Boot environment and verify that `boot_slot` still names the running slot with `upgrade_available=1`. If `boot_slot` changed concurrently while checks were running (such as via a manual slot switch to the alternate slot), `orbyt-healthcheck` MUST leave the updated environment untouched and log that the pending slot switch was preserved.

#### Scenario: A switch written during the checks
- **WHEN** an administrator queues a manual switch to the alternate slot while trial-boot checks are still polling and those checks subsequently pass
- **THEN** the U-Boot environment retains the alternate slot in trial mode, the running slot is not written over it, and no unexpected reboot occurs

### Requirement: Slot status query
A single CLI command SHALL report the active slot (`a` or `b`), confirmation status, timestamp and outcome of the latest health check, and any failed check names. Whenever U-Boot fell back within a single boot cycle because the primary configured `boot_slot` failed to load its kernel, both the CLI status output and syslog SHALL flag that fallback and name the failed primary slot while leaving the U-Boot environment untouched so the next boot retries it.

#### Scenario: Query status
- **WHEN** an administrator runs the CLI slot-status command
- **THEN** it prints the running slot (`a` or `b`), confirmed/trial state, and latest health-check timestamp, result, and failed checks (if any)

#### Scenario: The slot tried first did not boot
- **WHEN** the U-Boot environment designates one confirmed slot whose kernel failed to load so U-Boot booted the alternate slot and health checks pass
- **THEN** CLI status, LuCI, and syslog report that the environment-selected slot failed to boot while leaving `boot_slot` unchanged in the U-Boot environment

### Requirement: The trial watchdog starts first
The trial-boot deadline watchdog SHALL be armed by the earliest enabled `/etc/rc.d` init script ahead of all other boot scripts. Health verification MUST NOT depend on relative `init.d` startup ordering; instead, each check SHALL poll for its target readiness condition until its monotonic timeout expires.

#### Scenario: The image's boot scripts
- **WHEN** enabled `/etc/rc.d/S*` init scripts in the built rootfs image are sorted in execution order
- **THEN** the trial-boot deadline watchdog script runs first

#### Scenario: A service that starts after the health check
- **WHEN** a component with a registered health check starts later in the boot sequence after `orbyt-healthcheck` has already begun polling
- **THEN** `orbyt-healthcheck` keeps polling until the service comes up within the check timeout and confirms the trial boot
