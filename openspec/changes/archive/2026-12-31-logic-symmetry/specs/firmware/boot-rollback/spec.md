# Spec Delta

## MODIFIED Requirements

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
