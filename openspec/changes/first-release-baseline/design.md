# Design

## Context

- Nothing is released: the one stable release, of 2026-12-11, was deleted two days later, and no router outside the tests runs a build. The maintainer allows any breaking change (2026-12-21).
- A uci-defaults script runs at every slot's first boot, over a configuration an upgrade carried over too. Each change that brought defaults therefore added a script guarded by a marker of its own, so that a router of the build before took them once: after three months, twelve scripts, seven markers and eight keep.d lists set one configuration, and some of the scripts edited what an earlier one had set.
- The device's tools repaired what earlier builds had left, and tests held them to it: a scenario for an upgrade that brings dynamic DNS, certificates, the theme or the domain `internal`, and one for the messages of a crontab from before the releases' page.
- The documents recorded each change's measurements and each run of CI, some 180 rows by now, with the facts a reader needs between them.

## Goals / Non-Goals

**Goals:**
- A fresh install with the configuration it has today, from one script.
- No code, test or scenario that serves a state no release ever had.
- Documents that say what is and why, not how it came to be.

**Non-Goals:**
- Compatibility the outside world needs: SMB, TLS and share-link formats as peers speak them, BBRv1 beside BBRv3 (a choice of the maintainer's), the einat paths for kernels upstream supports.
- The write-ups in `docs/patches.md` and `docs/supply-chain/`: a patch's reasons and its verification are what its upstream reads.
- Renumbering patches: a number is a patch's identity (`docs/patches.md`).
- The toolchain scripts' comments on toolchains without a record: a change to those files builds the host stage anew, so they go with the next change that does.

## Decisions

### D1. The image's defaults in one script

`90-orbyt-defaults` sets every default the image has for the packages it takes from upstream: a function for each subject (the system, the network, port mapping, the services, the VPNs), one `uci commit`, and one marker, `/etc/orbyt-defaults`, written last, which `keep.d/orbyt` carries through upgrades. A configuration with the marker is left as it is, so an administrator's changes survive an upgrade whatever they are, as `test_upgrade_keeps_the_configuration` checks over every package the script sets. Orbyt's own packages keep their scripts (`80-orbyt-data`, `82-orbyt-sync`, `83-orbyt-proxy`), which set only what their configuration lacks.

A default that a later release brings is a script of its own with a marker of its own, numbered after this one, so that a released router takes it once (`docs/conventions.md`, First-boot defaults).

The old scripts and the new one, run over the same packages' configurations, give the same `uci show`.

Alternative: guards on each value in place of a marker (`[ "$(uci get …)" = <the package's default> ]`). A value the administrator set back to the package's default would be changed again at the next upgrade, and a deleted section would return.

### D2. The bootloader's environment, on every boot

`81_orbyt_ab_environment` writes `/etc/fw_env.config` whenever it is not exactly what the bootloader names on the kernel command line, and removes it when the bootloader names nothing or the boot disk is not found, saying so in the kernel log. It went through uboot-envtools' uci configuration before, and left a kept one in place under a bootloader older than the argument on the command line, which every image's own bootloader passes. The platform's `platform_copy_config`, which did nothing, goes too: `orbyt_ab_do_upgrade` puts the configuration on the new slot before it switches to it, and sysupgrade calls the step only where there is one (patch 0050).

### D3. A release's stamp, and one crontab line

A manifest without a release's stamp is refused, the current release's too: every release has one. The daily sync's line is written, in full, when the crontab names no sync; a line that is there stays, at whatever time it gives.

### D4. A configuration repository with a post-quantum key

config-init refuses a key file without a post-quantum key before it makes anything, and says how to add one. It encrypted to X25519 with a warning before, for the keys made before age-post-quantum; the project has none left. The push no longer removes the Tailscale login file of its predecessor.

### D5. The lock's sources move as one

`upstream.lock` has four columns. `reviewed` held daeuniverse's feed still until a person had read its commits; the feed is gone (proxy-page D1), and openwrt, packages and luci move weekly. The bump's `--source` and pin-audit's report of reviewed sources go with it. A source that needs a review first can bring the mark back, with the code that reads it.

### D6. Documents without a diary

`docs/ci.md` gives how long each job takes, from the last runs, warm and cold. A change's run is recorded in the change's `tasks.md`, which the archive keeps, and no longer in a document (`openspec/config.yaml`). The table of UBSan runs becomes the table of traps found, each with its patch; the sizes before and after each change, the current ones with what speed costs of them; the migration from the single-slot image, `docs/install.md`: writing the factory image to each board, and recovering one.

### D7. luci-bwc's records

The weekly UBSan run of 2026-12-19 (50538009178) failed one test on each board: `luci-bwc`, which records the history behind LuCI's realtime graphs, reads each record's time through a pointer to the largest record type, and the last of the load's 12-byte records lies off that type's alignment. Its patch, luci 0010, copies the time out with `memcpy()`, for upstream.

### D8. The proxy's page: the engine's messages apart from the backend's

The page showed the last ten lines that the engine, the services and the backend's process had logged, together. sing-box logs each connection and each query at the model's default level, and honk at `debug`, so a few seconds of traffic pushed the engine's lines out: an administrator who pressed Update now did not see what became of it, and `test_the_page_fetches_every_subscription`, whose model logs at `debug`, waited for its line in vain with either backend (run 50933350087, r4s). The page now has two lists of ten lines: the engine's and the services', and the selected backend's process's. A filter by severity was the alternative; sing-box reports each connection that fails as an error, so a node that is down would hide the engine's lines again.

### D9. The upgrade's tests in two suites

`firmware/test_ab_upgrade.py` had outgrown its job. On runners in eastus the suite took 127 minutes on the R6S (run 50792415313) and 144 and 141 on the R4S (run 50963084081, both attempts), of a job's 150, against 75 to 98 elsewhere. The budget is 83, for a runner 1.8 times slower (ci-system-split D1). The module holds two subjects: how an upgrade checks an image and writes the other slot, and what the new slot starts with and how one switches between the slots. The second becomes a capability, `firmware/ab-slots`, with its tests in `firmware/test_ab_slots.py`, since a test module holds its capability's tests. The suites: `upgrade` (`test_ab_upgrade.py`, `test_ab_layout.py`), `slots` (`test_ab_slots.py`, `test_health_check.py`), `boot` (`test_boot_rollback.py`), which was the next longest.

The same three jobs failed on limits of their tests: 120 seconds for a refusal of an image, 300 until an upgrade writes the slot. Both are checks of a whole image, one and two of them, and the images grew by a sixth with sing-box. The tests share one limit for a check now, 300 seconds, and the upgrade has two.

## Risks / Trade-offs

- [A router that ran an earlier build and is upgraded with its configuration kept has no `/etc/orbyt-defaults`, so the defaults are set over it] → No such router exists outside the tests; the pull request and this change say to install afresh, or to upgrade with `-n`, and push.
- [A default is lost in the merge of twelve scripts] → Both forms were run over the same package configurations and compared; the datapath's, the services' and the drill's tests read the values on a booted image.
- [A document loses a measurement someone wants] → The archive and git keep it.
