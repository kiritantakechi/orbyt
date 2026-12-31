# firmware/boot-rollback Specification

## Purpose
Control bootloader slot selection, count unconfirmed trial boots toward automatic fallback to the previous slot, and convert kernel hangs, oopses, and panics into counted hardware resets.

## Requirements

### Requirement: Slot selection from a persistent variable
U-Boot SHALL boot the slot designated by `boot_slot` in its persistent environment, defaulting to slot A whenever `boot_slot` is absent or invalid, and SHALL pass the active slot identifier on the Linux kernel command line. The persistent environment SHALL use two redundant copies on disk, alternating updates so an interrupted write leaves the prior valid copy intact.

#### Scenario: Select slot B
- **WHEN** the router boots with `boot_slot` set to `b`
- **THEN** Linux mounts `root-B` as its root filesystem and receives `b` as the active slot on the kernel command line

#### Scenario: Persistent variable missing or corrupted
- **WHEN** `boot_slot` is unset or both redundant copies of the U-Boot environment fail CRC verification
- **THEN** U-Boot falls back to booting slot A

#### Scenario: Environment write cut short
- **WHEN** a slot is in trial mode and a power reset corrupts the environment copy targeted by an in-flight write
- **THEN** U-Boot loads the intact redundant copy, continues booting the trial slot, and preserves the advancing `bootcount`

### Requirement: Persistent environment cannot override boot logic
U-Boot SHALL import strictly the three state variables `boot_slot`, `bootcount`, and `upgrade_available` from persistent storage. Slot-selection and rollback commands MUST execute from U-Boot's compiled-in environment so persisted variables with command names cannot hijack boot flow.

#### Scenario: Custom boot command in persistent environment
- **WHEN** an arbitrary `bootcmd` or slot-selection script is injected into the persistent U-Boot environment on disk and the device reboots
- **THEN** U-Boot ignores the injected script and executes its compiled-in slot-selection logic

### Requirement: Trial boot counting and automatic rollback
While `upgrade_available` equals `1`, each boot SHALL increment `bootcount`; once `bootcount` exceeds `3`, U-Boot SHALL flip `boot_slot` to the alternate slot, reset `upgrade_available` and `bootcount` to `0`, and boot that fallback slot. While `upgrade_available` equals `0`, U-Boot MUST neither increment `bootcount` nor write to boot storage during normal startup.

#### Scenario: New slot fails repeatedly
- **WHEN** a newly upgraded slot enters trial mode and three consecutive boots fail to confirm
- **THEN** on the fourth boot U-Boot switches `boot_slot` back to the prior slot and clears `upgrade_available` to `0`

#### Scenario: No counting during normal operation
- **WHEN** the router reboots normally with `upgrade_available` set to `0`
- **THEN** `bootcount` remains unchanged and U-Boot performs zero environment writes to the boot disk

#### Scenario: Current slot fails to load
- **WHEN** the selected slot's kernel FIT image fails to load or verify
- **THEN** U-Boot immediately attempts the alternate slot within the same boot cycle, halting at the bootloader if both slots fail rather than reboot-looping indefinitely

### Requirement: Hangs and panics reset the device
U-Boot SHALL arm the hardware watchdog with a 60-second timeout before jumping to Linux, and the built-in kernel driver SHALL service that running watchdog for at most 90 seconds (`watchdog.open_timeout=90`) until userspace opens `/dev/watchdog`. Thereafter, any userspace hang halting watchdog pings SHALL trigger a hardware reset, and any kernel panic SHALL trigger an automatic reboot within 10 seconds—each counting toward trial-boot rollback.

#### Scenario: Kernel panic
- **WHEN** a kernel panic occurs on a running router
- **THEN** the router reboots automatically within 10 seconds and increments `bootcount` if booting in trial mode

#### Scenario: Userspace stops feeding the watchdog
- **WHEN** `procd` stops servicing the hardware watchdog during a trial boot
- **THEN** the hardware watchdog resets the SoC upon timeout and U-Boot increments `bootcount`

#### Scenario: Watchdog armed before the kernel
- **WHEN** shipped U-Boot and kernel configurations are inspected
- **THEN** U-Boot enables the DesignWare watchdog at 60 seconds, Linux builds in the DesignWare driver with early keepalive enabled, and the kernel command line sets `watchdog.open_timeout=90`

### Requirement: An oops restarts the device
Once userspace `sysctl` initialization completes during boot, `kernel.panic_on_oops` SHALL be enabled so any runtime kernel oops immediately triggers a kernel panic and clean reboot rather than leaving the kernel running with dead tasks or held locks. Earlier driver-probe warnings or recoverable early-boot oopses prior to `sysctl` setup MUST NOT block booting.

#### Scenario: Kernel parameters of a running system
- **WHEN** a booted router's live `sysctl` parameters are inspected
- **THEN** `kernel.panic_on_oops` is enabled and panic auto-reboot is set to at most 10 seconds

### Requirement: A deadline for every trial boot
Every trial boot SHALL enforce a configurable monotonic-clock deadline measured from kernel start (immune to wall-clock adjustments). If `orbyt-healthcheck` has not confirmed the slot before that deadline expires—even if an earlier init script hangs indefinitely—the trial watchdog SHALL log a console message and force an immediate reboot counted toward rollback.

#### Scenario: A boot script hangs during a trial boot
- **WHEN** an init script ordered ahead of the health check blocks forever across consecutive boots of a trial slot
- **THEN** each boot logs a deadline timeout and reboots when the monotonic deadline expires, rolling back to the previous slot after three failed trial boots

### Requirement: Same slot logic on the device and in the emulator
All target boards and the QEMU emulator SHALL build U-Boot from one shared upstream source and common A/B slot script, differing solely in three board constants: boot-disk MMC controller index, serial console arguments, and FIT kernel boot command. Every board SHALL store both redundant environment copies at identical byte offsets on its boot MMC device, with its U-Boot device tree aliasing the boot controller to that MMC index.

#### Scenario: Compare the two bootloaders
- **WHEN** the compiled-in U-Boot environment of a physical board is compared against the QEMU bootloader's environment
- **THEN**:
  - all slot-selection and rollback scripts match identically outside the three board constants;
  - redundant environment offsets match the shared layout on the board's configured MMC index;
  - the board's U-Boot device tree aliases its boot storage controller to that exact MMC index

### Requirement: The system writes the environment where the bootloader reads it
U-Boot SHALL pass the byte offset and size of each redundant environment copy on the kernel command line. Userspace SHALL configure environment access strictly from those command-line coordinates during early boot—before the first `init.d` script runs and regardless of whether config was preserved. Without those coordinates, or where they cannot be recorded, userspace MUST NOT write the environment and `sysupgrade` MUST refuse before writing any slot.

#### Scenario: The environment where the bootloader names it
- **WHEN** Linux finishes early boot initialization
- **THEN** userspace reads and writes U-Boot environment copies exclusively at the exact offsets and sizes supplied on the kernel command line

#### Scenario: A bootloader that names no environment
- **WHEN** Linux boots without U-Boot environment coordinates on its command line and an upgrade is invoked
- **THEN** `sysupgrade` aborts before modifying either slot and explains that the U-Boot environment location is unknown

#### Scenario: The environment at the first boot script
- **WHEN** a freshly flashed slot boots for the first time without preserved configuration
- **THEN** the very first `init.d` boot script can already query the U-Boot environment and detect trial-boot mode

#### Scenario: Coordinates that cannot be recorded
- **WHEN** a writable layer holds the coordinates of an earlier boot and the current boot cannot write its own
- **THEN** no coordinates remain, and the kernel log names the failure
