# A/B slots

Each board's boot disk holds two complete, independent system slots—slot A and slot B—on the microSD card (NanoPi R4S) or onboard eMMC (NanoPi R6S). Both boards share an identical disk layout. U-Boot boots the slot designated by `boot_slot`; firmware upgrades write exclusively to the inactive slot and mark it as a trial boot, which the post-boot health check confirms or U-Boot automatically rolls back.

## Disk layout

| Offset | Contents | Size |
|---|---|---|
| `0x8000` | `idbloader`: SoC early loader (TPL + SPL from source on RK3399; `rkbin` DRAM init + SPL on RK3588S) | < 4 MiB |
| `0x3F8000` | Redundant U-Boot environment, copy 1 | 32 KiB |
| `0x400000` | Redundant U-Boot environment, copy 2 | 32 KiB |
| `0x800000` | `u-boot.itb` (U-Boot proper + TF-A `BL31`) | < 24 MiB |
| 32 MiB | `p1` `boot-A` (ext4: `kernel.img` FIT and staged upgrade configuration backup) | 64 MiB |
| | `p2` `root-A` (read-only EROFS followed at the next 64 KiB boundary by writable zstd F2FS overlay) | 1024 MiB |
| | `p3` `boot-B` | 64 MiB |
| | `p4` `root-B` | 1024 MiB |

The complete image occupies 2.2 GiB and fits any 4 GB microSD card; remaining space on the R6S's 32 GB eMMC stays unallocated. U-Boot is shared across both slots and modified only when flashing a full factory image.

Every boot withholds 4 MiB of the running slot's overlay from all writers, `root` included (`82_orbyt_overlay_reserve`): `overlayfs` cannot mount a completely full one, and the slot would come up in RAM with factory settings and no password.

## Environment variables

Persistent U-Boot storage exposes only three mutable runtime variables; slot selection and rollback logic is compiled directly into U-Boot (`uboot/orbyt-ab.env`) and cannot be overridden from stored environment data.

| Variable | Meaning |
|---|---|
| `boot_slot` | Active target slot (`a` or `b`); unset or invalid values default to `a` |
| `upgrade_available` | `1` while the target slot is in trial mode; `0` (or unset) once confirmed |
| `bootcount` | Consecutive unconfirmed trial boots; incremented and saved by U-Boot only while `upgrade_available=1` |

`bootlimit` is compiled in as `3`. Userspace inspects and updates the variables via `fw_printenv`, `fw_setenv`, and `orbyt-slot status`.

Both 32 KiB environment copies carry a generation counter and CRC. Every write—from U-Boot or Linux—overwrites the older generation, so a power cut or watchdog reset mid-write leaves the previous valid copy active; if both copies are corrupt, U-Boot falls back to its compiled-in default (slot A). U-Boot passes the environment layout on the kernel command line (`orbyt.env=0x8000@0x3F8000,0x8000@0x400000` alongside `orbyt.slot=`), and `/lib/preinit/81_orbyt_ab_environment` configures `/etc/fw_env.config` from those parameters on every boot before init scripts run—ignoring any stale `/etc/fw_env.config` restored from another device's backup. If the bootloader omits `orbyt.env`, userspace refuses to touch the environment and `sysupgrade` aborts before writing.

## State transitions

```
confirmed ──sysupgrade / orbyt-slot switch──▶ trial on inactive slot (upgrade_available=1, bootcount=0)
trial ──health check passes──▶ confirmed on running slot (upgrade_available=0, bootcount=0)
trial ──health check fails, panic, watchdog reset, or trial deadline──▶ reboot (bootcount + 1)
trial ──4th unconfirmed boot (bootcount > 3)──▶ U-Boot reverts boot_slot to previous slot, confirmed
```

Within a single power cycle, if the selected slot's kernel FIT fails to load, U-Boot automatically attempts the alternate slot (halting at the U-Boot prompt rather than reboot-looping if neither loads). U-Boot does not overwrite `boot_slot` on a one-shot load fallback so a transient storage read error never permanently reverts firmware or configuration; `orbyt-slot status`, syslog, and LuCI report the fallback (`fallback: slot b, which U-Boot tries first, did not boot`). The health check leaves the environment alone on such a boot: a trial goes on counting, and the fourth unconfirmed boot makes the slot that did boot the active one.

Before writing anything, `sysupgrade` pins the currently running slot as confirmed in the U-Boot environment (aborting immediately if the environment cannot be written). Only after the inactive slot's kernel, EROFS root, clean overlay marker, and preserved configuration archive are flushed to disk does `sysupgrade` switch `boot_slot` to the new slot with `upgrade_available=1`. Any power loss prior to that final environment commit boots the intact previous slot. The configuration archive remains on the new slot's boot partition until first-boot restoration commits it to the new overlay.

The post-boot health check (`orbyt-healthcheck`) passes once all built-in criteria and all executable checks in `/etc/healthcheck.d` succeed (WAN connectivity is intentionally excluded so ISP outages never roll back firmware upgrades):

- `/overlay` is backed by persistent storage rather than a RAM fallback tmpfs;
- `br-lan` is up with its configured IPv4 address;
- `fw4` has loaded its nftables ruleset, not the fallback that blocks forwarding when the ruleset fails to load;
- `dnsmasq`, `dropbear`, and `uhttpd` are listening on the LAN address across their configured ports (honoring custom HTTP/HTTPS/SSH/DNS ports and skipping services explicitly disabled by the administrator).

Every trial boot is bounded by a monotonic deadline (`orbyt-ab.trial.deadline`, 900 seconds from kernel boot by default). `orbyt-trial`, the earliest boot script, sleeps until that deadline and triggers a reboot if `orbyt-healthcheck` has not recorded a decision while the running slot remains on trial. Consequently, even a hung boot script that blocks `rc.d` before `orbyt-healthcheck` starts consumes one counted trial boot rather than wedging the slot indefinitely; procd terminates any still-running boot scripts when shutdown begins (openwrt patch 0034, [patches.md](patches.md)) and logs the timeout to `/dev/kmsg` for serial visibility.

While the running slot is on trial, `sysupgrade` and `orbyt-update` refuse to overwrite the inactive rollback slot. Just before clearing `upgrade_available`, `orbyt-healthcheck` re-reads the U-Boot environment and skips confirmation if `boot_slot` changed concurrently (such as via `orbyt-slot switch`).

## Manual recovery over serial console

Connect a 3.3V USB-TTL adapter to the board's debug UART (`1500000` baud on both NanoPi R4S and R6S; `PL011` in QEMU), interrupt U-Boot autoboot, and force confirmation of a known-good slot:

```
=> setenv boot_slot a
=> setenv upgrade_available 0
=> setenv bootcount 0
=> saveenv
=> run orbyt_boot
```

Substitute `b` to boot slot B. From a booted Linux shell, `orbyt-slot switch` switches to the alternate slot on trial without manual U-Boot commands.
