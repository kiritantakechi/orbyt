# Spec Delta

## ADDED Requirements

### Requirement: Kernel hardening
The kernel SHALL be built with the Kernel Self Protection Project's recommendations that cost little: the strong stack protector and a shadow call stack; a random stack offset per system call; zeroed stack variables and cleared call-used registers; random kmalloc caches; a stop on a corrupted list and a boot check for writable and executable mappings; BPF through the JIT only; the kernel log for privileged processes only, no line discipline autoload, no forced write through `/proc/<pid>/mem`.

#### Scenario: Check the kernel's hardening options
- **WHEN** the kernel configuration of a board's build is read
- **THEN** it sets `STACKPROTECTOR_STRONG`, `SHADOW_CALL_STACK`, `RANDOMIZE_KSTACK_OFFSET_DEFAULT`, `INIT_STACK_ALL_ZERO`, `ZERO_CALL_USED_REGS`, `RANDOM_KMALLOC_CACHES`, `BUG_ON_DATA_CORRUPTION`, `DEBUG_WX`, `BPF_JIT_ALWAYS_ON`, `SECURITY_DMESG_RESTRICT` and `PROC_MEM_NO_FORCE`, and leaves `LDISC_AUTOLOAD` unset

### Requirement: Kernel at a random address
The kernel SHALL place its image at a random virtual address at every boot (KASLR). The boards' U-Boot SHALL seed it from the SoC's random number generator, through `/chosen/kaslr-seed` in the device tree it starts the kernel with; in the emulator, QEMU's `virt` machine seeds it.

#### Scenario: Boot at a random address
- **WHEN** the kernel log of the router's boot is read
- **THEN** the kernel reports KASLR enabled

#### Scenario: Check the bootloader's seed
- **WHEN** the U-Boot configuration of a board's build is read
- **THEN** it has the driver model's RNG uclass and the Rockchip RNG driver, and neither measured boot nor the ARMv8 secure firmware support, under which U-Boot leaves the seed out

### Requirement: Landlock and Yama
The kernel SHALL start the Landlock security module, with which a process sandboxes itself, and Yama, which lets a process trace only its descendants, and no security module but those and the capability module.

#### Scenario: Check the security modules
- **WHEN** the kernel log of the router's boot and Yama's ptrace scope are read
- **THEN** the kernel initialized the capability module, Landlock and Yama, in that order and no other, and the ptrace scope is 1
