# Design

## Context

- `config/profiles` names each profile's seeds; seeds after a `|` apply to a board's configuration only, so the toolchain is built without them and its key (`scripts/toolchain-key.sh`) hashes the options of the seeds before it. `ubsan` was `dev` with `ubsan` after the bar.
- `build.yml` builds the `ci` profile, named in each step. Its host stage restores the toolchain from the actions cache, else from the registry, where main's runs publish it, attested (toolchain-registry). Each firmware job restores and, within the quota's room, saves one compiler cache per board, keyed by the board and the run; the `caches` job keeps the newest of each stage on main and deletes the rest (`scripts/cache-prune.sh`).
- A ubsan build compiles every C object anew (its flags differ), but Go's and Rust's caches, and the downloads, are the ci build's.

## Decisions

### D1. The ubsan profile on ci, built every week

`ubsan: … ci | ubsan`: the image CI tests and ships, instrumented. Its board-neutral seeds are ci's, so its toolchain key is ci's and a ubsan run restores main's toolchain like any run of main. `build.yml` gains a `schedule` (Saturday 18:00 UTC, Sunday 02:00 in Taipei, when no one waits for a build) and a `profile` input to `workflow_dispatch` (`ci` or `ubsan`). The workflow's `env.ORBYT_PROFILE` is `ubsan` for the schedule, the input for a dispatched run, else `ci`; every step that names a profile names `$ORBYT_PROFILE`. The workflow's variables reach every step, OpenWrt's make among them, whose `include/target.mk` takes `PROFILE` from the environment (`PROFILE?=`): named so, the variable chose a device profile `ci` and the build made no image, so the workflow's own variables are the project's by name (`ORBYT_`). The host stage outputs it for the jobs whose conditions cannot read `env`.

The run is the build workflow's, not a workflow of its own: a reusable workflow's caller must grant every permission its jobs ask for, the registry's and the signing's included, even when the jobs are skipped.

### D2. Nothing kept from a ubsan run

- **No compiler cache saved**: its objects are instrumented, of no use to a ci build, and the prune keeps a stage's newest cache, which would then be the ubsan run's. The firmware job's room step, which both saves depend on, runs for ci alone.
- **No cache pruned**: the `caches` job runs for ci alone.
- **No image audit**: the audit checks what ships, and a ubsan image holds the probe, which no shipped image may.
- **Nothing signed, drilled or published**: `sign` runs for ci alone, and the drill and the release follow it.
- **A group of its own**: the concurrency group names the profile, so the weekly run neither cancels nor is cancelled by a push to main.
- **Its drill check under another name**: the drill check runs in every run and decides from the jobs' results; with nothing signed it passes when the system tests did. A run dispatched on a pull request's branch reports its checks on the pull request's head, where a ubsan run's `upgrade-drill` would stand beside the ci run's, which the rules require (seen when the first full run's check failed on pull request 43). So a ubsan run names it `upgrade-drill of the ubsan build`; the job's name cannot read `env` and repeats the profile's expression, as the group does.

A trap fails the system test it happens in (quality/undefined-behavior), and the run with it. GitHub reports a failed scheduled run to whoever last changed the schedule.

### D3. A trap names its function

The kernel's report gives a trap's process, cut to fifteen characters, and its address as a file and an offset in it. That located a trap when the runs were made by hand, beside a build tree whose files kept their symbols; in CI, the system tests have the image alone, whose files OpenWrt strips. So a `ubsan` build keeps its files' symbol tables (`config/ubsan.seed`: strip in place of sstrip, which drops them, with `--strip-debug`; it ships nothing, and its root filesystem has room), and the harness, at the first trap, extracts the image's root filesystem from the emulator's disk, finds the file by its name and adds the function at that offset, from the file's full symbol table (`orbyt_tests.model.elf.function`). The first CI run found a trap in zsh's libncursesw that no local build reproduced, and that its report could not place; the second named it, `convert_32bits`, which reads xterm-256color (openwrt patch 0071). Nothing stripped at all (`CONFIG_NO_STRIP`), as the second run had it, leaves the kernel modules their debugging information too (the kernel's is full, for BTF): the firmware artifact grew from 0.40 GB to 1.39 GB, and three tests on the R6S that copy, write or read the image ran out of time.

### D4. Checks ask for no module

A build under UBSan runs slower, and what an ordinary build hides in its margins shows. The third run, on a stripped build, failed one test of the R4S's boot suite with no trap: einat's registered check outlasted the 3 s the health check's tests give a check. Asked by `ip` for pppoe-wan before PPPoE has made it, the kernel first runs its module loader for a module of that name (`netdev-pppoe-wan`), and kmodloader reads the image's modules to find one: 1.1 s of the check's 1.5 s in the cloud's QEMU rig, on an uninstrumented build. honk's test of the WAN did the same with no name at all while there was no default route (`netdev-`), in each round of the release sync's wait for the WAN, every 3.3 s in the rig for the first minutes after a boot without one. Both now ask sysfs whether the device is there first, as einat's LuCI page and honk's check of the LAN's devices already did (honk PKG_RELEASE 9, einat 4). A test of the health check puts a stand-in that records each request in place of the kernel's loader (`/proc/sys/kernel/modprobe`) while every registered check and honk's test run without the WAN: the image of 2026-12-11 asked for both, the fixed scripts for neither. Other processes ask meanwhile: on the R6S (run 49570341576) one of the daemons that the WAN's going down restarts asked for `netdev-pppoe-wan` while the checks ran. The asker waits in `call_usermodehelper_exec` until the loader ends, so the stand-in records each waiting process with it, by name and by a mark in its environment that the test gives the checks' commands; a command that surely asks shows the record names its askers.

## Risks / Trade-offs

- The firmware job compiles every C object without a compiler cache: a cold ci build took up to 241 minutes of the job's 330, and instrumented code takes longer. The first runs tell; past the limit, the ubsan run gets a compiler cache of its own under a stage name that the prune keeps apart.
- System tests under UBSan run slower; a suite near its 150-minute limit may need splitting for this profile. In the first run the R4S's upgrade suite took 131 minutes, the ci profile's about 75.
- On ci the profile builds what the dev one did not, every kmod and the packages they bring, and so meets copies of libtool that the last ubsan builds never met. Patch 0021 of the openwrt series stops a package whose libtool drops the sanitizer options and that autoreconf does not regenerate. The first dispatched run stopped at db (Berkeley DB), whose build system is in `dist/`: packages patch 0047 gives that copy the build's change, as openwrt 0056 does binutils'. The second stopped at db's three other copies, for SQL interfaces its build leaves out, so 0021 now checks the libtools a package's configure made, after it, rather than every copy the source carries. The hook is in `include/`, which the toolchain key hashes: this branch's runs and main's first after it build the toolchain cold.
