# testing/emulation Specification

## Purpose
Boot the unmodified shipped board factory image in QEMU with matching CPU architecture, MMC storage layout, multi-NIC network namespaces, USB 3 UAS hotplug, and deterministic fault injection so every system-level scenario is verified without physical hardware.

## Requirements

### Requirement: Boot the shipped artifacts
QEMU SHALL boot each board's unmodified shipped factory image directly through `uboot-orbyt-qemu`—compiled from the same U-Boot source and A/B slot script as physical boards (`firmware/boot-rollback`)—so U-Boot selects the active slot, loads that slot's kernel FIT, and supplies the kernel command line identically to hardware. Emulation MUST NOT pass an external kernel or rootfs image.

#### Scenario: Verify artifact provenance
- **WHEN** an emulator session starts
- **THEN**:
  - session logs record SHA-256 digests of the factory image and `uboot-orbyt-qemu` matching the build manifest;
  - the booted kernel comes directly from the active slot's FIT partition;
  - `/proc/cmdline` contains `orbyt.slot=a` and `fstools_overlay_compression_type=zstd`

### Requirement: The image as the board's boot disk
The factory image SHALL attach to QEMU over an emulated SD/MMC host controller matching the target board's boot media type (SD card on NanoPi R4S; eMMC on NanoPi R6S) so both U-Boot and Linux access an MMC block device with identical environment byte offsets. QEMU MUST NOT be invoked with `-kernel`, `-initrd`, or `-append` flags.

#### Scenario: The machine given to QEMU
- **WHEN** QEMU command-line arguments generated for a board are inspected
- **THEN** the factory image attaches as the board's SD or eMMC device on an SDHCI controller alongside `uboot-orbyt-qemu` and the machine DTB, with zero `-kernel`, `-initrd`, or `-append` flags

### Requirement: Boot with the board identity
The emulated machine SHALL expose the target board's exact DT compatible string (`friendlyarm,nanopi-r4s` or `friendlyarm,nanopi-r6s`) so OpenWrt `board.d` network setup, device scripts, and `sysupgrade` board-metadata checks execute the exact same code paths as physical hardware.

#### Scenario: Read board name
- **WHEN** `/tmp/sysinfo/board_name` (or `ubus call system board`) is queried inside the emulator
- **THEN** it reports the exact board identifier of the built image

### Requirement: Instruction set matches the device
QEMU SHALL emulate an Arm CPU model supporting the full instruction set targeted by the board's compiled binaries (`cortex-a72` with crypto extensions for NanoPi R4S; `cortex-a76` with crypto extensions for NanoPi R6S) so `-mcpu`-tuned userspace packages execute unmodified.

#### Scenario: Run userspace programs
- **WHEN** board-optimized binaries in the shipped image run inside the emulator
- **THEN** they execute cleanly with zero `SIGILL` illegal-instruction faults

### Requirement: Repeatable network topology
The emulator SHALL provision `virtio-net` ports matching each board's physical port count, order, and default roles (`WAN, LAN` on NanoPi R4S; `LAN, WAN, LAN` on NanoPi R6S). Each port SHALL wire into an isolated unprivileged Linux user/network namespace hosting emulated ISP services or LAN clients (giving multi-LAN boards independent LAN segments bridged by the router) without requiring host `root` or `sudo`.

#### Scenario: LAN client gets an address
- **WHEN** a client inside the emulated LAN namespace requests DHCP after router boot completes
- **THEN** it receives a `10.0.0.0/24` lease and reaches `10.0.0.1`

#### Scenario: No root privileges needed
- **WHEN** the emulator test suite runs under an unprivileged regular user account
- **THEN** both namespace network topologies and QEMU instances launch cleanly without `sudo`

#### Scenario: Clients on both LAN ports share one LAN
- **WHEN** clients attached to both LAN port segments on a dual-LAN board request DHCP leases
- **THEN** both receive `10.0.0.0/24` addresses and communicate across `br-lan` through the emulated router

### Requirement: Fault injection
The emulation harness SHALL support deterministic fault injection:
- immediate hard power cut (terminating QEMU without guest shutdown);
- hardware watchdog reset via the emulated PCI watchdog;
- early-boot serial console keystroke injection;
- fast disk/VM restoration to clean initial state between tests.

Every watchdog trigger and guest/host shutdown event SHALL be timestamped in a session sidecar log beside the serial console log to explain silent resets.

#### Scenario: Tests are isolated
- **WHEN** one test mutates router configuration and the next test starts
- **THEN** the subsequent test observes the clean initial image state

#### Scenario: Forced power cut
- **WHEN** a test triggers an immediate power cut on a running VM and restarts it
- **THEN** QEMU cold-boots from the same disk image preserving blocks flushed prior to power loss

#### Scenario: Watchdog reset logged
- **WHEN** userspace stops feeding `/dev/watchdog` and the emulated watchdog resets the VM
- **THEN** the emulator sidecar log records the watchdog reset timestamp even though serial console output shows no clean shutdown

### Requirement: USB storage
QEMU SHALL expose an xHCI USB 3 SuperSpeed controller supporting runtime hot-plug and hot-unplug of virtual disks on selectable ports over USB Attached SCSI (`uas`), exercising the firmware's own UAS storage stack. Hot-plugged USB disks SHALL remain attached across forced VM power cuts until explicitly unplugged by the test.

#### Scenario: Hot-plug a USB disk
- **WHEN** a test hot-plugs a virtual USB drive into a running VM and subsequently unplugs it
- **THEN** Linux binds the drive to the `uas` driver at SuperSpeed exposing `/dev/sd*`, and unplugging removes the block device cleanly

#### Scenario: Power cut with a disk plugged in
- **WHEN** a test forces a hard power cut while a virtual USB disk is plugged in and boots the VM back up
- **THEN** the rebooted guest enumerates the still-attached USB disk automatically

### Requirement: The board's cores
QEMU SHALL instantiate the target SoC's core count and populate per-CPU `capacity-dmips-mhz` DT properties matching the physical SoC so Linux's scheduler and `/sys/devices/system/cpu/cpu*/cpu_capacity` identify the board's performance (`big`) cores identically to hardware.

#### Scenario: Read core capacities
- **WHEN** `/sys/devices/system/cpu/cpu*/cpu_capacity` values are read inside the emulator
- **THEN** capacities match the SoC's big.LITTLE ratio normalized to `1024` on the board's performance cores

### Requirement: The router back at its snapshot
Restoring the emulated router to its post-boot VM snapshot SHALL resume host-to-guest connectivity immediately and synchronize the guest clock to within `2` seconds of the test runner, regardless of intervening guest state changes (including boots into failsafe mode using a different MAC address).

#### Scenario: Back from failsafe mode
- **WHEN** a test boots the router into OpenWrt failsafe mode and the harness restores the post-boot snapshot
- **THEN** network reachability recovers within seconds (without waiting out stale ARP neighbor timeouts) and the guest clock sits within `2` seconds of host time

### Requirement: The console's end is known
The harness SHALL drain the VM serial console continuously while QEMU runs and detect EOF/closure immediately whenever QEMU exits. Any in-flight wait for serial console output MUST fail immediately explaining that the console closed rather than hanging until timeout.

#### Scenario: QEMU exits while a test waits for the console
- **WHEN** QEMU terminates unexpectedly while a test is awaiting a serial console pattern
- **THEN** the console wait aborts immediately reporting premature console EOF
