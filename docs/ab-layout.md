# A/B slots

The boot disk holds two complete systems, slot A and slot B: the SD card on the NanoPi R4S, the eMMC on the NanoPi R6S. The layout is the same on both. U-Boot boots the slot named by `boot_slot`; an upgrade writes the other slot and makes it a trial slot, which the health check confirms or U-Boot rolls back (r4s-ab-rollback).

## Layout

| Offset | Content | Size |
|---|---|---|
| `0x8000` | idbloader: the SoC's loader (TPL and SPL on the RK3399; rkbin's DRAM initialization and SPL on the RK3588S) | < 4 MiB |
| `0x3F8000` | U-Boot environment, first copy | 32 KiB |
| `0x400000` | U-Boot environment, second copy | 32 KiB |
| `0x800000` | u-boot.itb (U-Boot + TF-A) | < 24 MiB |
| 32 MiB | p1 boot-A (ext4: `kernel.img`, the configuration handed over on upgrade) | 64 MiB |
| | p2 root-A (EROFS, then its f2fs overlay from the next 64 KiB boundary) | 1024 MiB |
| | p3 boot-B | 64 MiB |
| | p4 root-B | 1024 MiB |

The whole image is 2.2 GiB, so any 4 GB SD card holds it; on the R6S's 32 GB eMMC the rest stays unused. U-Boot is shared by both slots and only changes when the factory image is written again.

## Variables

U-Boot reads only these three from the stored environment; the logic that uses them is built into U-Boot (`uboot/orbyt-ab.env`).

| Variable | Meaning |
|---|---|
| `boot_slot` | `a` or `b`: the slot to boot. Missing or anything else means `a`. |
| `upgrade_available` | `1` while the slot is on trial, `0` or missing once it is confirmed. |
| `bootcount` | Boots of the trial slot so far; U-Boot counts and saves it only while `upgrade_available` is 1. |

`bootlimit` is 3 and built in. Linux reads and writes the variables with `fw_printenv` and `fw_setenv`; `orbyt-slot status` shows them.

The environment is stored twice. Each write, U-Boot's or Linux's, replaces the older copy and gives it a serial flag one higher, and U-Boot reads the valid copy with the higher flag; with neither valid, it uses its built-in default, which boots slot A. A reset in the middle of a write, by a power cut or the watchdog, so leaves the previous state in effect. U-Boot names its copies on the kernel command line, `orbyt.env=0x8000@0x3F8000,0x8000@0x400000` (size and offset of each), next to `orbyt.slot=`, and the system points `fw_printenv` and `fw_setenv` there on every boot, in preinit, before the first boot script (`/lib/preinit/81_orbyt_ab_environment`), whatever the configuration it kept names: a backup made on another boot disk names that one. Under a U-Boot that names none, the system leaves the environment alone, and an upgrade refuses.

## States

```
confirmed ──sysupgrade / orbyt-slot switch──▶ trial of the other slot
trial ──health check passes──▶ confirmed (this slot)
trial ──health check fails, panic, watchdog, or undecided at the deadline: reboot──▶ trial, bootcount + 1
trial ──4th unconfirmed boot (bootcount > 3)──▶ U-Boot switches back: confirmed (the previous slot)
```

Within one power cycle U-Boot also falls back to the other slot when a slot's kernel does not load; if neither loads, it stops at its prompt instead of looping. It saves nothing of a fallback, so `boot_slot` goes on naming the slot that did not boot, and the next start tries that one first again: one misread of the disk does not take a router back to its older release and the settings of its time for good. Meanwhile the log, `orbyt-slot status` and the web page say so (`fallback: slot b, which U-Boot tries first, did not boot`). A slot that runs because a trial slot did not load is confirmed by the health check, as the trial is over.

An upgrade first makes the running slot the confirmed boot slot, whichever the environment named, and writes nothing when it cannot. Only once the other slot is whole, its overlay cleared and the configuration's backup on its boot partition, does it point `boot_slot` there, as a trial. A power cut before that leaves an environment that names a slot that boots. The backup stays on the boot partition until the new slot's first boot has its copy on the disk.

The health check passes once all of this holds, and every check in `/etc/healthcheck.d` passes; the WAN is never a criterion:

- the settings are kept on a disk: `/overlay` is mounted from one, not left to the overlay in RAM that the system falls back to;
- the LAN is up with an address;
- the firewall's ruleset is loaded;
- dnsmasq, SSH and the web server listen on the LAN's address, on the ports their configuration names: the `port` of dnsmasq's instances, the `Port` of dropbear's, and `uhttpd.main`'s `listen_http` and `listen_https`. A configuration that moves the web interface, to 20080 and 20443 say, so keeps its upgrades.

What an administrator turned off, a service disabled at boot or an instance in its configuration, is not asked for.

A trial boot has a deadline, `orbyt-ab.trial.deadline` seconds from the kernel's start on the monotonic clock (900 by default). `orbyt-trial`, the first boot script, waits for it on a trial boot of the running slot, and reboots when the health check has recorded no result by then and the environment still names the running slot on trial: a boot script that never returns, which keeps the health check (the last boot script) from ever starting, so costs one counted boot, and three of them roll back, instead of holding the slot on trial for ever. The reboot cancels the hung script: procd's shutdown stops the boot scripts still running before it runs its own (patch 0048, `docs/patches.md`). It writes to the kernel log, which the console shows on a boot that never got as far as SSH.

While the running slot is on trial, sysupgrade refuses to write the other slot, the one a rollback returns to (`Slot a is on trial: ...`); `orbyt-update` never forces past it. The health check confirms a trial only while the environment still names the slot it named when the checks began: an `orbyt-slot switch` written meanwhile stays.

## Recovering by hand over the serial console

Connect to the board's debug UART (1500000 baud on both boards; the emulator's console is the PL011), press a key while U-Boot counts down, and make a slot the confirmed one:

```
=> setenv boot_slot a
=> setenv upgrade_available 0
=> setenv bootcount 0
=> saveenv
=> run orbyt_boot
```

Replace `a` with `b` for slot B. From a running system, `orbyt-slot switch` does the same for the other slot, as a trial that the health check confirms.
