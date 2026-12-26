# Patches

Every patch the project carries or prepares is a file in the repository:
- `patches/openwrt`, `patches/packages` and `patches/luci`: the series applied to the sources (`just patch`);
- `patches/qemu`: QEMU's, built into the emulator (`nix/qemu.nix`);
- `patches/pebble`: Pebble's, built into the tests' ACME server (`nix/pebble.nix`);
- `feed/*/*/patches`: the feed packages' own, applied by OpenWrt as it builds them;
- `docs/upstream`: prepared for upstream, not carried.

Nothing is submitted upstream, as a pull request, an issue or a mail, without the maintainer's consent. The patches meant for upstream are prepared here; whether and when to submit them is the maintainer's decision.

## What a patch fixes

A patch fixes a fault where it lies, in the component whose code is wrong: a package, a tool such as the linker, or the compiler. It does so in a form that component's upstream could take, and it does not trade generality away to suit this project: it does not turn a feature off, narrow a mode, serialize work or stand in for a missing part, and it keeps working every configuration upstream supports (a fallback for older kernels, the old path for upstream's images). A patch to a tool or to the toolchain is a file in OpenWrt's `tools/<tool>/patches` or `toolchain/<component>/patches-*`, added by a patch of the series. When a general fix replaces a workaround, the workaround goes in the same step.

`Inappropriate` is for what only exists in this project, such as its A/B slot layout and its boards' images.

## Form

A patch takes the form its upstream expects (patch-form):

- A patch of the openwrt, packages and luci series is `git format-patch` output of its series commit, as `just patch` applies it: `git -c core.abbrev=7 format-patch -N -1 --zero-commit --no-signature`. Its subject stays within 60 characters and its message lines within 75, trailers aside, as OpenWrt's commit checks ask; a backport keeps upstream's message. A shorter subject renames the file; its number stays.
- A package patch that a series patch adds, under `package/*/patches` or a feed's, is in the form `make package/<name>/refresh` writes: quilt with `QUILT_DIFF_OPTS=-p` and `refresh -p ab --no-index --no-timestamps`, at the source the series pins, under a git-am header (From, Date, Subject, the message, `---`), so that its own project can take it with `git am`. A backport keeps upstream's header.
- A patch of honk's (`feed/net/honk/patches`) has a Conventional Commits subject, as honk's history does.
- Code in a patch follows the file it changes: the upstream's idiom comes first, even where a newer one exists.
- A patch written here names its author by the maintainer's real name, Takechi Kiritan, in From and Signed-off-by, as OpenWrt's packages and LuCI ask; a patch by someone else keeps its author.

`tests/build/test_upstream_pinning.py` checks the limits and the package patches' form.

## Upstream status

Every patch file states its upstream status in an `Upstream-Status` trailer, in OpenEmbedded's vocabulary, which Buildroot follows as well:

| Status | Meaning |
|---|---|
| `Pending` | Meant for upstream, not submitted |
| `Submitted [<where>]` | Submitted, under review: the pull request or the mail |
| `Backport [<source>]` | Taken from upstream or another primary source |
| `Inappropriate [<reason>]` | Specific to this project |

In a patch made by `git format-patch`, the trailer ends the message, before the `---` line, where `git interpret-trailers --parse` reads it. A plain diff carries it in its header, before the first `diff`. The status lives in the patch, so a patch that moves or goes takes its status along, and no list elsewhere can drift from the files.

A patch's number is its identity. A dropped patch leaves its number unused, no patch is renumbered, and a new patch takes the next free number, so that a number in a message, a document or a test always means the same patch. The series apply in the order of their numbers, so a patch of a package that the series updates is written against the updated version and comes after the update, under a new number if it was there before.

Every `Pending` and `Submitted` patch has a write-up below, which names its file; every write-up names a patch that exists. `tests/build/test_upstream_pinning.py` checks the trailers and holds the two in step.

## Patches meant for upstream

The write-ups follow, by where their patch lives, each in its file's order; every one has the same sections, in this order: Problem, Why it matters here, What the patch does (or the patches do, for a patch that adds several), Verification log.

## The openwrt series

### qosify configured whenever its daemon comes up

Patch: `patches/openwrt/0006-qosify-configure-the-daemon-whenever-it-comes-up.patch`, for openwrt/openwrt.

Problem: qosify's init script configures the daemon from `service_running`, the `running` action, which procd runs after a start and after a respawn, but which every status query runs as well: `/etc/init.d/qosify running` and rpcd's `rc list`, which LuCI's Startup page calls, each send the daemon its whole configuration again, with `reset`. The function also waited only 10 seconds for the daemon's ubus object, which a busy boot can take longer to register. Upstream's umdns and bridger configure their daemons from `service_running` too.

Why it matters here: qosify shapes and classifies the WAN of every image (network/qos), from boot on.

What the patch does: qosify's init reloads the daemon whenever its ubus object appears (`procd_add_reload_object_trigger qosify`, patch 0054): at boot, at a start and after a respawn; a status query sends it nothing. `service_running` is rc.common's again, which tells whether the service runs. `PKG_RELEASE` goes to 2. Until 2026-11-21 the patch waited for the object from `service_running` in the background (patch-hygiene D1).

Verification log: 2026-11-21 on the emulated R4S with that earlier version, qosify's init logging each run and its caller: procd ran `running` right after the boot's start and again after the daemon was killed and respawned, so `test_a_boot_shapes_the_upload` and `test_a_respawned_daemon_shapes_the_upload_again` passed, and `test_a_status_query_leaves_the_daemon_alone` failed, `ubus monitor` showing the running action's `config` call with `"reset":true`.

### rockchip: IRQ affinity for every net device

Patch: `patches/openwrt/0007-rockchip-wait-for-a-NIC-s-IRQ-only-on-that-NIC-s-own.patch`, for openwrt/openwrt.

Problem: `40-net-smp-affinity` runs its whole body on every net `add` event, whatever the device: each bridge, veth or tunnel sets every NIC's IRQ affinity again and waits up to ten seconds per NIC for the IRQ to show in `/proc/interrupts`. procd runs hotplug scripts one after another, so a NIC whose IRQ carries another name (the emulator's virtio NICs) holds up every later net event: dae's own veths and a container bridge were bound minutes late.

Why it matters here: honk's veths and podman's bridge must be bound within the transparent proxy's 60 seconds (network/transparent-proxy), and the emulator's NICs, whose IRQs carry other names, held up every net event after them.

What the patch does: `set_interface_core` waits for a NIC's IRQ only on that NIC's own event. Any other net event still sets the affinity of every NIC whose IRQ is listed already, and skips the others without waiting. A NIC's driver may request its IRQ only when the NIC is brought up, as r8169 and stmmac do, so the IRQ can appear after the NIC's own event stopped waiting: the next net device to appear then sets it, as before the patch.

Verification log: 2026-09-29, a bridge created after dae is bound within the spec's 60 seconds (`tests/network/transparent_proxy/test_honk.py`).

2026-10-05: the script run with stand-ins for `/proc/interrupts` and `/proc/irq` (the emulator's virtio IRQs never match): a bridge's event set eth0, whose IRQ was listed, and skipped eth1, whose IRQ was not, at once; the next event set both. On the devices, the IRQs of the NICs are not checked by a test.

### ubox: a log file on a disk that is not mounted

Patch: `patches/openwrt/0008-ubox-log-to-a-file-only-while-its-mount-point-is-mou.patch`, for openwrt/openwrt.

Problem: the log service leaves its log file out while the file's fstab mount point is not mounted, but only at boot. A start or reload later on, such as the reload that any change to the system configuration brings, creates the directory on the root filesystem and logs there: onto the flash, underneath where the disk mounts.

Why it matters here: the persistent log is `/mnt/data/logs/messages`, on the data disk (r4s-services D2).

What the patch does: the log file is left out whenever a mount point that holds it is not mounted (`procd_mountpoints_ready`, patch 0035: of mount points within one another, every one counts, where the old check took any); its mount trigger starts it once the mount point is mounted, as at boot. The triggers are set before the service looks (`procd_set_triggers`, patch 0078), so a disk mounted between the look and the start's end is not missed. `PKG_RELEASE` goes to 4.

Verification log: 2026-09-29, in the emulator the log service restarted while the data disk is absent writes nothing to the SD card, and starts writing to the disk when it is plugged in (`tests/storage/data_disk/test_disk.py`). 2026-12-24, with procd and ubusd built for the host and the init script under busybox: with the disk mounted right after the look, the script as it was started no reader until the next mount; as the patch has it, the reader runs.

2026-10-05, without `boot()`: `tests/storage/data_disk/test_disk.py` passes on both boards' `-O3` builds.

### qosify: an interface on a replaced device

Patch: `patches/openwrt/0010-qosify-start-an-interface-anew-on-a-replaced-device.patch` (adds the package patch `100-interface-start-an-interface-anew-on-a-replaced-device.patch`), for git.openwrt.org/project/qosify.

Problem: qosify sets an interface up on its device once, and takes it as set up for as long as it finds the interface up on a device of that name. pppoe-wan is a new device for every PPP session. When one session ends and the next starts before qosify handles the hotplug events (they run one after another, and a busy router runs them late), qosify finds the interface up on "pppoe-wan" again and leaves it be: the new device has neither the cake qdisc nor the classifiers, and nothing is shaped or classified until the interface goes down again.

Why it matters here: the emulator hit it after a redial, in CI (run 36793323171) and locally with every CPU of the VM kept busy, where `ubus call qosify status` showed `wan` active on pppoe-wan while the device carried only its default qdisc.

What the patch does: a package patch for qosify remembers the index of the device an interface was set up on, and starts the interface anew when its device has another name or another index. Upstream, it belongs to the qosify repository rather than to openwrt.git; the OpenWrt patch carries it until then. `PKG_RELEASE` goes to 3.

Verification log: 2026-10-01, with every CPU of the VM kept busy, the second redial without the patch left pppoe-wan without qosify; with it, eight rounds of restarts and redials left einat and qosify on pppoe-wan every time, 14 to 28 s after the session came up.

### build: stamps that hold across checkouts and follow the flags

Patch: `patches/openwrt/0011-build-name-prepared-stamps-after-content-and-target-.patch`, for openwrt/openwrt.

Problem: the prepared stamps of packages and of the kernel are named after a hash of their files, which covers the files' modification times unless `CONFIG_AUTOREMOVE` is set. Another checkout of the same sources gives every file a new time, and with it every stamp a new name: a host package built in one checkout is prepared and built again in the other. And no stamp names the flags the packages are compiled with: changing `CONFIG_TARGET_OPTIMIZATION` or `CONFIG_EXTRA_OPTIMIZATION` rebuilds nothing, and every package keeps its objects of the old flags.

Why it matters here: CI's host job packs Go's host build with its stamps, and each firmware job unpacks it into a fresh checkout (build-acceleration D4); with times in the stamps' names, every firmware job would build Go again. And toolchain-o3 changes the target's flags, which the packages of a tree's earlier builds would otherwise keep.

What the patch does: the prepared stamps of packages (`PKG_FILES_MD5`) and of the kernel always hash content, as `CONFIG_AUTOREMOVE` builds already do. A host build's `rdep` looks only for files newer than its stamp, so an edit, or a touch to force a rebuild, still rebuilds, and a checkout of the same content does not. A target package and the kernel still prepare again when a file's time changes, as their `rdep` under `CONFIG_AUTOREBUILD` also compares a list of the files' times (`.dep_files`); the patch leaves that as it is, and a build with nothing changed keeps their times instead (`scripts/patch.sh` moves the tree in one checkout). Each target package's prepared stamp also hashes the symbols of the optimization flags `TARGET_CFLAGS` starts with (`TARGET_FLAGS_DEPENDS` in `rules.mk`: `CONFIG_TARGET_OPTIMIZATION`, `CONFIG_DEBUG`, `CONFIG_EXTRA_OPTIMIZATION`), so a package prepared with other flags is prepared, and so built, anew. A configured stamp would not do: configuring again keeps the build directory, and with it most of a package's objects. The kernel needs no such stamp, as Kbuild compares every object's command line.

Verification log: 2026-10-04, on the VM. With every file of the packages feed's `lang/golang` set to 2020, Go's host build prepared nothing again: its prepared stamp kept the name of its files' content, where the former name, of their paths and times, changed. Dropping `-fno-plt` from `config/toolchain.seed` prepared all 132 target packages of the R4S again, and neither the kernel nor the host builds; restoring it, the same 132. A first try with `-g0` failed in the kernel, which takes `CONFIG_EXTRA_OPTIMIZATION`, all but `-fno-plt`, as its `KCFLAGS`: without debug information, its modules' BTF could not be made.

### kernel: the modules pass ignores what the image pass writes

Patch: `patches/openwrt/0012-kernel-the-modules-pass-ignores-what-the-image-pass-.patch`, for openwrt/openwrt.

Problem: `Kernel/Make` skips kbuild when its command line is the one of its last run and no file of the kernel tree is newer than that run's stamp. The image pass runs after the modules pass and writes `vmlinux.symvers`, which modpost writes whenever it links `vmlinux` alone. The next build's modules pass finds that file newer than its stamp and runs kbuild, which removes `vmlinux` and `System.map` first and so links the kernel again, BTF included; the image pass then runs again in turn. No build ever skips kbuild.

Why it matters here: a build with nothing changed linked the kernel again in 6.5 of its minutes (5:45 for the modules pass, 0:43 for the image pass, on the VM; build-acceleration, task 2.4).

What the patch does: what the image pass writes into the kernel tree, `vmlinux`, `vmlinux.symvers`, `System.map` and the boot images (`KERNEL_MAKE_OUTPUTS_modules`), is left out of the modules pass's scan, as the build system files at the top of the tree are: the outputs of the pass that follows are no inputs of the modules pass. A file that is, such as a module's source, still makes the modules pass build. Until 2026-11-21 the patch refreshed the modules pass's stamp after the image pass instead (patch-hygiene D4).

Verification log: 2026-10-04 and 2026-10-05, on the VM, with the earlier version: every build with nothing changed skipped kbuild in both passes, in 2.5 s; with `net/sched/act_csum.c` touched, `make target/linux/install` linked the kernel again and `make target/linux/compile` then built `act_csum.ko` again. 2026-11-21, on the R4S's tree after a build with nothing changed in the kernel: the image pass had written `vmlinux.symvers` alone outside the top level's dot files. With this version, `make target/linux/compile target/linux/install` with nothing changed left both passes' stamps as they were (9 s); with `net/sched/act_csum.c` touched, the modules pass built `act_csum.ko` again (6 min, the kernel linked again) and the image pass then ran (3 min); the next run with nothing changed left both stamps again (27 s).

### download: a package's source only has to be there

Patch: `patches/openwrt/0013-download-depend-on-a-package-s-source-only-being-the.patch`, for openwrt/openwrt.

Problem: a package's prepared stamp depends on every file the package downloads (`DOWNLOAD_RDEP` in `include/download.mk`), by modification time. A download that lands after the stamp, in a fresh download directory or in a tree whose build directories a cache restored, makes make prepare the package again, although the file is the one the package's hash names.

Why it matters here: CI's firmware jobs restore the toolchain, whose stamps include Go's host build, before `make download` runs. On 2026-10-04 main's first run after its download cache was gone (run 37220393208) downloaded Go's and Rust's sources after the restore, built both host toolchains again in each board's job, and failed the check that a board's build compiles no part of the toolchain.

What the patch does: the download becomes an order-only prerequisite of the stamps. The stamp's name covers the package's files, its Makefile among them, which names each download and its hash, so another source still gets another stamp; and a missing download is still fetched before the package is prepared.

Verification log: 2026-10-05, on the VM. With Go's source made newer than its host build's prepared stamp, Go's host build was prepared and built again without the patch (382 s), and was up to date with it (8 s).

### ppp: a PPPoE service name's length checked before it is truncated

Patch: `patches/openwrt/0014-ppp-pppoe-check-a-service-name-s-length-before-trunc.patch` (adds the package patch `209-pppoe-check-a-service-name-s-length-before-truncating-it.patch`), for github.com/ppp-project/ppp.

Problem: pppd's PPPoE plugin truncates the service name's length to the 16 bits of its tag before `sendPADI` and `sendPADR` check the room the tag takes in the packet. A name of 65532 bytes or more makes the tag's length wrap and passes the check, and the name overflows the 1528-byte packet on the stack: `sendPADI` copies all of it, `sendPADR` up to 65535 bytes. The name comes from the `rp_pppoe_service` option (UCI's `service`), which takes a string of any length. ppp's master and 2.5.5 have the same code.

Why it matters here: `pppoe.so` dials the WAN of every image. Only root sets the name, but an overflow of a stack buffer is undefined behavior that `-O3` is free to exploit, and the review of the build's warnings (docs/undefined-behavior.md) found it next to the lines GCC flagged.

What the patch does: both functions check the room with the untruncated length, so a name that does not fit fails discovery with "Would create too-long packet", as any other tag that does not fit does; `sendPADI` copies as many bytes as the tag states.

Verification log: 2026-10-05, found by the review of the R4S's UB-indicative warnings at `-O3` (toolchain-o3 task 3.3) and patched; the patched pppd builds in both boards' images since. No test reaches the overflow: a service name that long is root's alone to set.

### build: each job's output whole in a package's log

Patch: `patches/openwrt/0016-build-write-each-job-s-output-whole-to-a-package-s-l.patch`, for openwrt/openwrt.

Problem: a package built in parallel runs its jobs beside each other, and each compiler writes its diagnostics to the package's log as it goes. A diagnostic is written in pieces, its "In function" context and its chain of inlined calls apart from the message, so the pieces of jobs running at once interleave: a warning follows another job's context, and a reader of the log places it in the wrong function or in none.

Why it matters here: the build reports the UB-indicative warnings of each package from its log, by function (`docs/undefined-behavior.md`). bash's warnings were placed in different functions on the two boards.

What the patch does: a parallel package's make runs with `--output-sync=target`, which writes each job's output once the job ends. The jobs still run in parallel under the build's jobserver; only their output is held back. Make passes the option on to the makes it starts, among them the one GCC runs for a link's LTO jobs under the jobserver.

Verification log: 2026-10-05, on the VM: the make that GCC ran for bash's LTRANS jobs had `-Otarget` and the build's output-sync mutex in its `MAKEFLAGS`, and no log of either board's build held a diagnostic cut by another job's output.

### build: sanitizers at the link

Patch: `patches/openwrt/0017-build-link-with-the-sanitizers-packages-compile-with.patch`, for openwrt/openwrt.

Problem: a sanitizer is a link option too: the link adds the sanitizer's runtime, or with `-fsanitize-trap` leaves it out, and under LTO GCC expands the checks only at the link, as traps or as calls into the runtime, by the options on the link line (lto-wrapper passes no sanitizer option on from the objects). Packages compile with `TARGET_CFLAGS`, but many link with `TARGET_LDFLAGS` alone, as make's built-in rule and meson do.

Why it matters here: the `ubsan` profile (`docs/undefined-behavior.md`) compiles every package with `-fsanitize=undefined -fsanitize-trap=undefined`. mtd and glib2, which use LTO, linked their checks as calls into libubsan, which OpenWrt's musl toolchain does not have.

What the patch does: `include/package.mk` adds the sanitizer options of `TARGET_CFLAGS` to `TARGET_LDFLAGS`. A build without sanitizers is unchanged.

Verification log: 2026-10-06, on the VM, in the R4S's `ubsan` tree: without the patch, mtd's link failed on undefined `__ubsan_handle_add_overflow` and `__ubsan_handle_sub_overflow`, and glib2's on four; with it, mtd linked with no call into the runtime and 264 trap instructions.

### libtool: every sanitizer option passed to the link

Patch: `patches/openwrt/0019-tools-libtool-pass-every-sanitizer-option-to-the-lin.patch` (adds the libtool patch `tools/libtool/patches/150-pass-every-sanitizer-option-through-to-the-link.patch`), for GNU libtool, carried by openwrt/openwrt until then.

Problem: libtool passes `-fsanitize=*` to the compiler driver that links, but drops the sanitizers' other options, `-fsanitize-trap=*` and `-fsanitize-recover=*` among them. Those decide what the link does: with `-fsanitize=undefined` alone GCC links libubsan, while with `-fsanitize-trap=undefined` too it needs no runtime; and under LTO GCC expands the checks at the link by the options on its line.

Why it matters here: in the `ubsan` profile, libmd, libmnl and musl-fts failed to link for want of a libubsan the toolchain does not have, and `libnftnl.so`, which uses LTO, linked five calls into it.

What the patch does: libtool passes every option that starts with `-fsanitize` through, as it already does those that start with `-fno-sanitize`. Upstream, the patch belongs to libtool's `build-aux/ltmain.in`.

Verification log: 2026-10-06, on the VM: libmd, libmnl and musl-fts linked under LTO with `-fsanitize-trap` and no call into a runtime once their libtool passed every sanitizer option (patch 0021 gives their own copies this patch's change). 2026-12-16: refreshed for libtool 2.6.2 (openwrt 97ac10f), whose option list gained `--target=*`, `-resource-dir=*` and `-W*` beside the changed line; 2.6.2 still passes `-fsanitize=*` alone. The patch applies without fuzz after OpenWrt's libtool patches.

### gcc: each LTRANS job's output whole

Patch: `patches/openwrt/0020-toolchain-gcc-write-each-LTRANS-job-s-output-whole.patch` (adds the GCC patch `toolchain/gcc/patches-15.x/990-lto-wrapper-write-each-LTRANS-job-s-output-whole.patch`), for GCC, carried by openwrt/openwrt until then.

Problem: when lto-wrapper runs a link's LTRANS jobs in parallel through make, the jobs write their diagnostics to the same stream as they go, in pieces, and those of jobs running at once interleave. Under a jobserver the make inherits the build's flags, but a package built without one has lto-wrapper start make with a number of jobs of its own (`-flto=auto`) and no flags from above.

Why it matters here: the warnings of such a package's link would be placed in the wrong function, as bash's were before patch 0016. Running those jobs one after another (`-flto=1`) would have avoided it by giving up their parallelism.

What the patch does: lto-wrapper runs its make with `--output-sync=target`, so each job's output is written whole once the job ends, and the jobs keep running in parallel. GNU make has had the option since 4.0, and lto-wrapper already needs GNU make to run LTRANS in parallel.

Verification log: `tests/quality/test_undefined_behavior.py`, on every build of both boards: each warning lies in the function its review names.

### build: the build's libtool for the packages, in a build that sanitizes

Patch: `patches/openwrt/0021-build-sanitizing-builds-use-the-build-s-libtool.patch`, for openwrt/openwrt.

Problem: most packages built with autotools carry their own copy of libtool, which passes `-fsanitize=` to the link but drops the sanitizers' other options, `-fsanitize-trap` among them. Patch 0019 fixes libtool itself, but reaches only the packages that OpenWrt regenerates with its own libtool, those that ask for the libtool or autoreconf fixup.

Why it matters here: in the `ubsan` profile, libmd, among others, failed to link for want of libubsan.

What the patch does: in a build whose `TARGET_CFLAGS` sanitize, a package whose build system uses libtool (a `configure.ac` calls `LT_INIT`, `AC_PROG_LIBTOOL` or `AM_PROG_LIBTOOL`) and carries an `ltmain.sh` that drops the sanitizer options gets the build's libtool by autoreconf, as `PKG_FIXUP:=libtool` does, OpenWrt's own way. Once the package is configured, a libtool its configure made (one written since the package was prepared) that still drops them, in a package whose build system does not regenerate, stops the build (binutils' copy has the change instead, patch 0056, and db's, packages patch 0047). A copy that no configure reads stops nothing: db carries three for its SQL interfaces, which its build leaves out, beside two libtool scripts its tarball ships, made in 2011 and 2012. A package that does not use libtool keeps its build system, whatever copy it carries: e2fsprogs links its libraries by its own rules. One that ships a build with libtool beside the CMake one OpenWrt runs (jansson, pcre2, lzo) is regenerated as well, which its build does not read. GCC's LTO link does not take `-fsanitize-trap` from the objects it links (patch-hygiene D3's first way), so a link needs the option, and the build's libtool passes it. A build without sanitizers is unchanged. It replaces an edit of every package's `ltmain.sh` with `sed`.

Verification log: 2026-10-06, on the VM, in the R4S's `ubsan` tree, of the patch's first form (the `sed`): the 27 copies of libtool in the R4S's packages, 2.2.7a to 2.5.4, all have the line. libffi (libtool 2.4.7), libmd, libmnl and musl-fts linked under LTO with no call into a runtime and 4,909, 1,290, 92 and 222 trap instructions. 2026-11-22, on the VM, in the R4S's `ubsan` tree: without either form, libmd failed to link; libmnl and musl-fts linked, regenerating their build systems already, and libffi linked as well, though its libtool does not pass the option. With this form, the four link with no call into a runtime and as many trap instructions as with the first form: 4,870, 1,290, 92 and 222. libffi's build directories, which regenerating its build system broke in October, build. A whole `ubsan` build of the R4S then stopped at binutils, whose build system autoreconf cannot regenerate (`aclocal`: no `libtool.m4`): OpenWrt's autoreconf goes on after a failure, and libsframe's link asked for libubsan (`mold: fatal: library not found: ubsan`). The hook stops such a package now: binutils without patch 0056 stopped before its configure with the copy named, and with it built unregenerated, its six libraries with no call into a runtime; libmd, regenerated, likewise. The next whole build stopped at e2fsprogs, whose `configure.ac` uses no libtool and whose `config/ltmain.sh` nothing reads, after the hook had regenerated its `configure` for nothing: the hook acts on packages whose build system uses libtool since. 2026-11-23, at f8c6710, the R4S's whole `ubsan` build passed: its own check found no call into a runtime in the root filesystem, the 28 copies of libtool its configure scripts made all pass the options, and libffi, libmd, libmnl and musl-fts linked with no call into a runtime and 4,870, 1,290, 92 and 222 trap instructions; the dev profile's packages are the ones before the patch but for base-files' revision and the theme's own change. 2026-12-14, the first `ubsan` runs of the ci profile, which builds every kmod and what they bring, stopped twice at db: once at its `dist/ltmain.sh`, which its build reads (packages patch 0047), then at the three copies of its SQL interfaces, which it does not. The check moved after the configure, to the libtools it makes: run as `package.mk` runs it on db's source configured natively, it passes with 0047 and names `build_unix/libtool` without it, and names the libtool of a package configured with libtool 2.4.7's own `ltmain.sh`.

### busybox: printf without arithmetic on a null pointer

Patch: `patches/openwrt/0022-busybox-printf-do-not-subtract-from-a-null-pointer.patch` (adds the busybox patch `package/utils/busybox/patches/800-printf-do-not-subtract-from-a-null-pointer.patch`), for busybox, carried by openwrt/openwrt until then.

Problem: `print_direc()` tells a `*` for the width from the one of `.*` by comparing the place of the first `*` less one with that of `.*`. In a conversion without a `*`, `strchr()` returns NULL, and the comparison subtracts one from a null pointer, which is undefined behavior.

Why it matters here: the `ubsan` profile's first run (`docs/undefined-behavior.md`) trapped here: 384 traps during one boot, in every init script and tool that runs printf, the log service's and the health check's among them.

What the patch does: it compares only when the conversion has a `*`.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### libubox: 64-bit integers read without assuming alignment

Patch: `patches/openwrt/0025-libubox-blobmsg_json-do-not-assume-aligned-64-bit-in.patch` (adds the libubox patch `package/libs/libubox/patches/100-blobmsg_json-read-64-bit-integers-without-assuming-alignment.patch`), for git.openwrt.org/project/libubox, carried by openwrt/openwrt until then.

Problem: blob attributes are padded to four bytes, so the data of an `INT64` attribute is only four-byte aligned, and `blobmsg_format_element()` read it with a 64-bit load, which is undefined behavior.

Why it matters here: the `ubsan` profile's first run (`docs/undefined-behavior.md`) trapped here: `ubus call` trapped printing a reply with a 64-bit value.

What the patch does: the value is read with `blobmsg_get_u64()`, two aligned 32-bit words, as the `DOUBLE` case already does through `blobmsg_get_double()`.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### netifd: container_of_safe for nodes that may be null

Patch: `patches/openwrt/0026-netifd-take-container_of_safe-of-nodes-that-may-be-n.patch` (adds the netifd patch `package/network/config/netifd/patches/100-netifd-take-container_of_safe-of-nodes-that-may-be-null.patch`), for git.openwrt.org/project/netifd, carried by openwrt/openwrt until then.

Problem: netifd's vlist update callbacks get the old or the new node as NULL when an entry is added or removed, and `interface_update_prefix()` is called with a NULL tree too. Four of them compute `container_of()` of those pointers before they look at them, which is pointer arithmetic on a null pointer.

Why it matters here: the `ubsan` profile's first run (`docs/undefined-behavior.md`) trapped here: netifd trapped adding a delegated prefix, and the network never came up, so no system test could reach the router.

What the patch does: `interface_update()`, `interface_update_proto_neighbor()`, `__interface_update_route()` and `interface_update_prefix()` use `container_of_safe()`, which keeps NULL, as the other callbacks check before they convert.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### ppp: the host name hashed without signed overflow

Patch: `patches/openwrt/0027-ppp-pppd-hash-the-host-name-without-signed-overflow.patch` (adds the ppp patch `package/network/services/ppp/patches/210-pppd-hash-the-host-name-without-signed-overflow.patch`), for ppp-project/ppp, carried by openwrt/openwrt until then.

Problem: pppd seeds its random numbers with `get_host_seed()`, which hashes the host name into an `int`, `h = h * 37 + c`, from 407. Any name longer than six characters overflows it, which is undefined behavior.

Why it matters here: with every earlier trap fixed, the `ubsan` profile's second run trapped in pppd's `magic_init()` at every start, so the WAN never came up.

What the patch does: the hash is computed in `unsigned int`, which wraps, and takes each character as an unsigned byte.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### gcc: no flexible array size without its object's initializer

Patch: `patches/openwrt/0028-toolchain-gcc-flexible-array-size-needs-the-initiali.patch` (adds the GCC patch `toolchain/gcc/patches-15.x/991-tree-no-flexible-array-size-without-its-object-s-initializer.patch`), for GCC, carried by openwrt/openwrt until then.

Problem: `component_ref_size()` takes the size of an initialized flexible array member from its object's initializer, and gives up for an extern object, whose initializer it cannot see. Under LTO, a partition other than the one that defines the object cannot see the initializer either, as `DECL_INITIAL` is `error_mark_node` there. It then took the size of the struct alone, so the member looked empty, and `-fsanitize=object-size` turned every function there that reads it into a trap.

Why it matters here: the `ubsan` profile's third run trapped in nftables' `ct_print()`, which walks a statically initialized flexible array of symbols and had become a single trap: `nft` trapped printing any rule with a ct expression. Without the object-size check, the same function compiles to its code.

What the patch does: the size is unknown when the initializer is not available, as it already is for an extern object.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### odhcp6c: no variable length array of zero IA_NA addresses

Patch: `patches/openwrt/0029-odhcp6c-no-variable-length-array-of-zero-IA_NA-addre.patch` (adds the odhcp6c patch `package/network/ipv6/odhcp6c/patches/100-dhcpv6-no-variable-length-array-of-zero-IA_NA-addresses.patch`), for git.openwrt.org/project/odhcp6c, carried by openwrt/openwrt until then.

Problem: `dhcpv6_send()` puts the IA_NA addresses in a variable length array as long as their count. That is zero until the client holds an address, and always when it asks for prefixes only, and a variable length array of length zero is undefined behavior.

Why it matters here: the `ubsan` profile's third run trapped here when odhcp6c sent its first Solicit on the WAN.

What the patch does: the addresses are allocated with `alloca()`, as the IA_PD options already are, and their length is taken from their count.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### fstools: a UUID formatted without assuming its alignment

Patch: `patches/openwrt/0030-fstools-format-a-UUID-without-assuming-its-alignment.patch` (adds the fstools patch `package/system/fstools/patches/100-libblkid-tiny-format-a-UUID-without-assuming-its-alignment.patch`), for git.openwrt.org/project/fstools, carried by openwrt/openwrt until then.

Problem: libblkid-tiny's `blkid_probe_set_uuid_as()` reads the UUID it is given through an `unsigned short` pointer, but the probes pass pointers into on-disk structures of any alignment: btrfs passes its device item's UUID, at the odd offset 0x10b of the superblock. A misaligned load is undefined behavior, and the function made it even for a name it ignores.

Why it matters here: the `ubsan` profile's fourth run trapped here: `block info` died on the data disk that `orbyt-data init` had just formatted, so the data disk was never set up, and every module that uses it failed.

What the patch does: the UUID is formatted a byte at a time, which gives the same text.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### ucode: ubus values read without assuming their alignment

Patch: `patches/openwrt/0031-ucode-ubus-read-blob-values-without-assuming-alignme.patch` (adds the ucode patch `package/utils/ucode/patches/120-ubus-read-blob-values-without-assuming-their-alignment.patch`), for github.com/ucode-lang/ucode, carried by openwrt/openwrt until then.

Problem: the ubus module's `blob_to_ucv()` reads 64-bit integers and doubles through a `uint64_t` pointer, but blob attributes are padded to four bytes, so their data is only four-byte aligned: a misaligned load, which is undefined behavior. It is the fault of patch 0025, in ucode's copy of the conversion.

Why it matters here: the `ubsan` profile's first R6S run trapped here: uhttpd's ucode handler died converting a ubus reply with such a value, and the metrics stopped after the first collector.

What the patch does: every scalar is read with libubox's `blobmsg_get_*()` accessors, whose `blobmsg_get_u64()` reads two aligned 32-bit words.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### qosify: DNS packets received with the IP header aligned

Patch: `patches/openwrt/0032-qosify-dns-receive-packets-with-the-IP-header-aligne.patch` (adds the qosify patch `package/network/config/qosify/patches/101-dns-receive-packets-with-the-IP-header-aligned.patch`), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until then.

Problem: `qosify_dns_socket_cb()` receives each packet at the start of its buffer, so the IP header, after the 14-byte Ethernet header, is two bytes off a four-byte boundary, and qosify reads it through a `struct ip` or `struct ip6_hdr` pointer, whose alignment is four: a misaligned access, which is undefined behavior.

Why it matters here: the `ubsan` profile's second R6S run trapped here once, when a DNS reply reached qosify's DNS socket during a trial boot.

What the patch does: the packets are received two bytes into a four-byte aligned buffer, as the kernel's `NET_IP_ALIGN` does, so the IP header is aligned, with a VLAN tag or without. It is the least change that fixes today's qosify; patch 0034's DNS sockets, which receive each packet from its IP header on, start the aligned buffer with it instead.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### base-files: the firmware keys in /etc/usign/keys

Patch: `patches/openwrt/0033-base-files-fwtool-read-firmware-keys-from-etc-usign-.patch`, for openwrt/openwrt.

Problem: sysupgrade checks an image's signature with ucert against the keys in `/etc/opkg/keys` (`fwtool_check_signature()`). They are usign keys, kept in opkg's directory, which an image built with apk no longer needs for anything else.

Why it matters here: the image has no opkg left, and no `/etc/opkg` (`device-modernization` D5): orbyt-keyring puts the release keys in `/etc/usign/keys`, and sysupgrade has to find them there.

What the patch does: `fwtool_check_signature()` reads `/etc/usign/keys`, named after the tool whose keys they are as `/etc/apk/keys` is, and `/etc/opkg/keys` on an image without that directory, so upstream's images check their signatures as before.

Verification log: the firmware/ab-upgrade tests take a signed upgrade and refuse an unsigned one on both boards.

### qosify: tcx links, and DNS names learnt on each device

Patch: `patches/openwrt/0034-qosify-attach-as-tcx-links-learn-DNS-names-on-each-d.patch` (adds the qosify patches `package/network/config/qosify/patches/102-dns-learn-from-a-packet-socket-on-each-device.patch` and `103-interface-attach-the-classifiers-as-tcx-links.patch`, and passes the `defaults` option `tcx` on in the init script), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until then.

Problem: qosify attaches its classifiers as `cls_bpf` filters under `clsact`, and redirects with tc filters: two flower filters, one for IPv4 and one for IPv6, redirect DNS replies to `ifb-dns`, and a mirred filter sends the ingress to the interface's ifb when it is shaped. All of them stay on the device when qosify is killed. A program attached as a tcx link runs before them whatever either asks for. DNS learning reads the mirrored packets from a raw socket on `ifb-dns` as Ethernet frames, but the packets of a device without a link-layer header, such as pppoe-wan, come without one, so qosify learns no name there.

Why it matters here: einat runs as tcx links on pppoe-wan, so qosify's filters were the only legacy filters on the WAN port, and their order after einat held by the kernel's rule that tcx runs first rather than by anything either asked for (`device-modernization` D4). A rule by DNS name never matched on the PPPoE WAN. honk's WAN ingress program attaches after what is there at each start of it, so a classifier that takes the packets to the ifb from a place in the tcx chain would hide the ingress from it (failure-paths D18).

What the patches do:
- 102: DNS learning opens a packet socket on each device qosify sets up, with `PACKET_IGNORE_OUTGOING` and a classic BPF filter for UDP from port 53 over IPv4 (not a later fragment) or IPv6. The filter reads from the network header on, so one filter serves every link layer, and it looks past a VLAN tag that the kernel left in the packet, the inner tag of a double-tagged one, as qosify's parser did. On an Ethernet device the socket is `SOCK_RAW`, whose frames keep their Ethernet header: the header says whether such a tag comes first. A `SOCK_DGRAM` socket reports the protocol behind the tag and keeps the tag in the packet (`vlan_get_protocol_dgram()`, kernel 6.10 on), so its reader cannot tell where the IP header starts. On any other device, which has no VLAN tags, the socket is `SOCK_DGRAM`, whose packets start with their IP header whatever the link layer. It gets a copy of each reply, which goes on untouched. The socket is registered for errors too, which it reads like packets: without that, uloop drops it on the first, `ENETDOWN` as its device goes down, so that nothing reads it once the device is up again, and closing it skipped a socket uloop no longer held, one per redial. `ifb-dns` and its filters go, and the socket goes with the device's setup and with the process. DNS over TCP was never learnt (the parser takes UDP alone), and still is not.
- 103: the classifiers attach as tcx links with `BPF_F_AFTER` (`bpf_link_create()` on the loaded program), but for the ingress classifier while the ingress is shaped: a redirect ends the chain, so it is a `cls_bpf` filter under `clsact`, which the kernel runs after every tcx program, whenever each of them attached. Of the links, einat asks to run first (`BPF_F_BEFORE`), so the order holds whichever starts first. The program is named `qosify_classify`, as a tcx link has no name of its own to tell it from einat's. The links go with the process, however it ends, and with the device; patch 0010's start anew on a replaced device attaches anew. The ingress classifier redirects to the interface's ifb itself (`bpf_redirect()`), when the ifb's index is in the `ingress_ifb` map, which qosify writes once the ifb exists: without one, the packets go on unshaped, where an index of 0 would have dropped them all. On a device without a link-layer header, the packet first gets an Ethernet header, which the ifb strips as it returns the packet (an ifb takes link-layer frames, and at ingress `bpf_skb_change_head()` has no MTU limit); that ifb's cake gets `overhead 0`, so that it counts from the network header, as with the mirred filter, and not that header too (the configured options may set another overhead). A kernel that refuses a tcx link (`EINVAL` or `EOPNOTSUPP`) gets `cls_bpf` under `clsact`, which runs after every tcx program, as does the `defaults` option `tcx` set to 0 on any kernel; qosify adds `clsact` only for such a filter.

Verification log: the network/tc-hook-order and network/qos tests on both boards: einat's tcx programs first and qosify's after them, with no legacy filter and no ifb; the ingress classifier under `clsact` behind them while the ingress is shaped; a `dns:` rule classifying a flow on pppoe-wan; ingress shaping through the ifb; and the `clsact` fallback with `tcx` set to 0. 2026-10-11, with every CPU of the VM kept busy, eight rounds of restarts of qosify and einat and redials on the R6S left einat's programs and then qosify's on pppoe-wan's tcx hooks every time, 26 to 36 s after the restarts and 27 to 42 s after the hang-ups. 2026-10-26, the socket filter on a veth pair and a tun device in a network namespace, with the parse of `qosify_dns_recv()`: of 26 crafted packets (untagged, 802.1Q, 802.1ad and double-tagged; IPv4 with and without options, fragments; IPv6; wrong ports and TCP), the 14 UDP replies from port 53 arrived with their IP header found and four-byte aligned, and none of the others.

### procd: init scripts triggered on unmounts too

Patch: `patches/openwrt/0035-procd-trigger-init-scripts-on-unmounts-too.patch`, for openwrt/openwrt. Until 2026-11-21 it carried the three fixes that are now 0051 to 0053 (patch-hygiene D2).

Problem: `procd.sh` gives init scripts mount triggers for `mount.add` only, so a service whose disk is unmounted keeps serving from the mount point until someone restarts it.

Why it matters here: ksmbd's shares are on the data disk, and services/file-sharing requires that no share be offered once the disk is gone (`device-robustness` D1, D3).

What the patch does: one helper registers a trigger for an event and an action on the mount points that hold the given paths. `_procd_add_action_mount_trigger` is it with `mount.add`, as before, and the new `_procd_add_action_unmount_trigger`, with `procd_add_restart_unmount_trigger` and `procd_add_reload_unmount_trigger`, with `mount.remove`. A single mount point's trigger is the same as before, and `_procd_add_mount_trigger` keeps its arguments. With patch 0036 `mount.remove` follows the unmount, as `mount.add` follows the mount: an action that reads `/proc/mounts` finds the mount point gone.

Verification log: 2026-10-12, the triggers `procd.sh` builds, compared before and after with the build tree's host `jshn`: the same for one mount point with restart, reload and start (as ubox's log, ksmbd-tools, transmission, nfs-kernel-server and postgresql call them), and `mount.remove` from the unmount helpers. 2026-11-08: with `mount.remove` after the unmount (patch 0036) an unmount trigger is a mount trigger on that event, its action without arguments. 2026-11-21: 0035 and 0051 to 0053 give the `procd.sh` the one patch did.

### fstools: mount.remove once the device is unmounted, with its mount point

Patch: `patches/openwrt/0036-fstools-send-mount.remove-once-the-device-is-unmount.patch` (adds the fstools patch `package/system/fstools/patches/101-blockd-send-mount.remove-once-the-device-is-unmounted.patch`), for fstools, carried by openwrt/openwrt until then. Two patches until 2026-11-21, 0036 and 0044, the second rewriting the first's lines; one fault of one function, so one patch (patch-hygiene D2).

Problem: when a hotplugged device is removed, `block` has blockd forget the device (`hotplug` with `remove`) before it unmounts it, and blockd sends `mount.remove` from `block`'s `umount` call, before the unmount, while `mount.add` follows the mount. blockd's `umount` handler then no longer finds the device, and sends the mount point it kept in a static buffer from an earlier unmount, or none; and a service that a `mount.remove` trigger reloads could find the mount point still mounted, with nothing telling it to look again.

Why it matters here: the data disk is a hotplug mount at `/mnt/data`, and ksmbd's unmount trigger (patch 0035) waits for a `mount.remove` that names it (`device-robustness` D2). procd.sh's unmount triggers had to tell their action which mount point was going, with a trigger per mount point and an argument every init script had to take; and a reload for another reason, between that action and the unmount, would have started ksmbd on a disk about to go (device-integrity D7).

What the patch does: `block` unmounts a removed device first and has blockd forget it after; it reports a finished unmount with blockd's new `umounted` call, and blockd sends `mount.remove` from that, with the mount point of the device just unmounted, or none for a device it does not know. The hotplug scripts still run before the unmount, and a failed unmount sends no event. Nothing else in the tree listens for `mount.remove`. `PKG_RELEASE` goes to 3.

Verification log: on both boards, `echo remove` to the data disk's `uevent` gives a `mount.remove` that names `/mnt/data` (the file-sharing test "Data disk removed while sharing"). The window is at most blockd's 3 s; the file-sharing test "Data disk removed while an unmount script runs" holds the unmount script that long, has a reload asked for meanwhile, and fails on a build without the patch: the SMB service stays running. 2026-11-21: the merged patch gives the fstools source tree the two did (`84478ca9`).

### qosify: an interface's ifb shown as the daemon names it

Patch: `patches/openwrt/0037-qosify-show-each-interface-s-ifb-as-the-daemon-repor.patch` (adds the qosify patch `package/network/config/qosify/patches/104-interface-report-each-interface-s-ifb-in-its-status.patch`, and changes `qosify-status`), for git.openwrt.org/project/qosify, carried by openwrt/openwrt until then.

Problem: `qosify-status` derives the name of an interface's ifb in a way of its own, `printf %.16s "ifb-$ifname"`. For a device name of 12 to 15 characters, that is no interface name at all, and not the one the daemon gives the ifb: the name's first two characters and its last nine. The daemon itself took that tail from before the name until qosify 21cc618 (2026-10-14), which the pin of 2026-10-25 brought; the patch had carried the same fix until then.

Why it matters here: ingress shaping redirects to the interface's ifb (patch 0034), and a VLAN or a tunnel can have a long name (`device-robustness` D5).

What the patch does: `ubus call qosify status` reports each active interface's ifb as `ifb`, and `qosify-status` shows that device. `PKG_RELEASE` goes to 7.

Verification log: the network/qos test "Ingress shaping on a device with a long name" on both boards.

### toolchain: rebuilt with its targets when its inputs change

Patch: `patches/openwrt/0038-toolchain-rebuild-it-and-its-targets-when-its-inputs.patch`, for openwrt/openwrt.

Problem: the toolchain components name their prepared stamps without their content, so a component is built again only once its build directory is gone. Only buildbot mode cleans up: it removes the toolchain when `toolchain_hash`, the hash of the files under `toolchain/`, changes, and `check-toolchain-clean.sh` runs `make targetclean` when the GCC version or `toolchain/build_version` does. Outside buildbot mode, a changed toolchain patch leaves the old toolchain in place. No mode covers the generic kernel patches, from which the toolchain's kernel headers come. The cleanup also reaches only the configuration at hand: other target directories built with the same toolchain keep objects of the old one.

Why it matters here: patch 0020 added a GCC patch, and `just toolchain-build dev` in an existing tree did not rebuild GCC. Every board builds in directories of its own on the one board-neutral toolchain (board-model D2), so cleaning the configuration at hand would leave the other board's packages compiled by the old toolchain (`build-integrity` D1, D2).

What the patch does:
- `.ver_check` holds upstream's `toolchain_hash`, the one GCC's version string carries, and a hash of the generic kernel files of the configured kernel version, taken by the same function (`toolchain_files_hash`, upstream's hash made one of paths): the kernel version file, the backport, pending and hack directories, and the files directories, as `include/target.mk` picks them. GCC's version string keeps upstream's hash of `toolchain/` alone. A toolchain built from other files is removed with its build directory, to be built anew as a whole: its three GCC passes share one source tree, so rebuilding a component alone would leave the toolchain partly old. A hash of `toolchain/` that cannot be taken, as without `mkhash`, stops the build, instead of comparing unequal and removing the toolchain.
- Each target build directory records the toolchain it was built with, by directory name and content (`$(BUILD_DIR)/.toolchain`). When that is not the toolchain at hand, the build and staging directories are removed, so a change of the GCC version or the C library, which builds a toolchain in another directory, cleans the target too.
- Both checks run where buildbot mode's ran, and under its lock: every make that reads the top-level Makefile remakes the `info.mk` it includes before building anything, so the first make of a build decides, before world starts any other. They run in every mode.
- `toolchain/build_version` is a file of `toolchain/`, so bumping it still rebuilds. `check-toolchain-clean.sh`, `toolchain_rebuild_check` and `.toolchain_build_ver` go.

The first make after the patch rebuilds the toolchain and each target once, as none has the new records yet; so did the first after upstream's hash replaced the content hash the patch had taken itself (`find_md5_reproducible`), on 2026-10-26.

Verification log: `tests/build/boards` runs the patched check on a stand-in tree: "Keep each board's build with its toolchain" for the target records, "Keep the toolchain in buildbot mode" and "Check the version from parallel makes" for the toolchain's.

2026-10-12, on the VM with the dev profile: the first `just build r4s dev` after the patch found a toolchain whose record named a git commit, built it anew as a whole, Rust's host toolchain with it, and built the R4S anew. A second `just build r4s dev` compiled nothing: its time report held only the kernel's two forced passes (41 s), and ccache saw no cacheable call. `just build r6s dev` then kept the toolchain and built the R6S anew, as its build directory had no record yet.

2026-10-13, on the VM: with a scratch GCC patch that changes nothing built (a new file in GCC's source), `just build r4s dev` built the toolchain anew and compiled all 475 stages of the R4S, at 14.8 % ccache hits, as the new compiler differs; `just build r6s dev` kept that toolchain and compiled all 481 stages of the R6S. With the patch removed, the R4S's build built the toolchain anew again, and both boards compiled every stage anew, at 99.99 % hits: the toolchain built without the patch is the one built before it, whose entries ccache kept. CI's run 38305783785 built the toolchain in the ci profile, which is buildbot mode, and neither board's build compiled any part of it.

### procd: firmware images validated without blocking

Patch: `patches/openwrt/0039-procd-validate-firmware-images-without-blocking.patch` (adds the procd patch `package/system/procd/patches/100-system-validate-images-without-blocking-the-main-loop.patch`), for procd, carried by openwrt/openwrt until then.

Problem: procd's `system` object validates an upgrade image, for `validate_firmware_image` and in `sysupgrade` before the upgrade starts, by running `/usr/libexec/validate_firmware_image` and reading its output with a blocking `read()` in its main loop until the script ends. Meanwhile procd answers no ubus call, supervises no service and feeds no watchdog. A validation longer than procd's 30 s watchdog timeout resets the device before the upgrade begins. The validation script opens the image several times (fwtool's signature and metadata checks, then `platform_check_image`), so a large image on a slow device can take that long. The result went into a global `blob_buf`, and the error message into a static buffer.

Why it matters here: in the emulator on a slow host, the A/B tests' upgrades reset the router now and then before they began, and the trial came back on the wrong slot (CI runs 37293958173, 38252151081 and 38696888543). On the VM, with the session on four host cores that `stress-ng` slows, the A/B upgrade module reset seven times a run, and a monitor in the guest found procd in `anon_pipe_read` for the last 22 to 28 s before each reset (`procd-async-validation`).

What the patch does: a validation keeps its pipe's read end, non-blocking, in procd's event loop, with its own JSON tokenizer, result and error message, and the request deferred. When the output holds a whole JSON object, fails or ends, it answers the request: `validate_firmware_image` with the result, and `sysupgrade` by checking the result and starting the upgrade, with the same replies and statuses as before. Both ends of the pipe are close-on-exec, so the services procd starts meanwhile do not inherit them. `PKG_RELEASE` goes to 3.

Alternatives considered: pinging the watchdog while reading would leave ubus and service supervision waiting; a thread would be the first in procd, whose event loop already serves the job; a time limit on the validation would be a new policy, which the old code did not have.

Verification log: the firmware/ab-upgrade test "A validation slower than the watchdog" validates a FIFO that nobody writes for 45 s. Without the patch, its first `ubus call system board` meanwhile times out; with it, procd answers throughout, the router keeps its boot, and the validation answers once its checks end (2026-10-17, both boards). The A/B upgrade module on four host cores that `stress-ng` slows reset the router seven to nine times a run without the patch, and not once in two runs with it (2026-10-18, R4S). CI run 39060253957 passed on both boards.

### U-Boot: configured without asking

Patch: `patches/openwrt/0040-uboot-rockchip-configure-without-asking.patch` (adds the U-Boot patches `package/boot/uboot-rockchip/patches/120-kconfig-run-olddefconfig-after-merging-fragments.patch` and `121-kconfig-default-to-zero-if-int-hex-symbol-lacks-default.patch`, which the emulator's U-Boot takes too), for U-Boot, carried by openwrt/openwrt until then. Both are backports of Linux commits by Masahiro Yamada.

Problem: U-Boot's `scripts/kconfig/Makefile` merges a configuration fragment (`make <defconfig> <fragment>.config`) and then pipes `yes ""` into `make oldconfig`, so that every symbol the fragment brings up takes its default. U-Boot's Kconfig gives an int or hex symbol without a default an empty value, which is no valid one: `oldconfig` asks it again on every empty answer, and the merge never ends. Were the merge to end, the next `oldconfig` or `syncconfig` would ask it again at the end of its input, for ever. Linux merges with `olddefconfig` since 3266c806dc86 (2019) and gives such a symbol zero since 6262afa10ef7 (6.8); upstream U-Boot has neither.

Why it matters here: every board's U-Boot and the emulator's merge `orbyt-ab.config` and a board fragment onto their defconfig, and then, as both set `UBOOT_CUSTOMIZE_CONFIG`, OpenWrt's `include/u-boot.mk` changes `.config` with `scripts/config` and runs `make oldconfig`. On 2026-10-15 the emulator's build asked for `ENV_ADDR_REDUND` for two hours and filled the work volume, once `orbyt-ab.config` turned on the second environment copy while the emulator's defconfig still kept the environment in flash (`trial-boot-resilience`, `uboot-config-merge`).

What the patches do:
- 120, Linux's 3266c806dc86 as it is: the rule runs `olddefconfig` after the merge, which asks nothing and gives the configuration `yes ""` gives wherever it ends.
- 121, Linux's 6262afa10ef7: an int symbol without a default is `0`, a hex one `0x0`. U-Boot's `sym_calc_value()` starts a number from `symbol_empty`, so its two cases set the tristate too.
- `PKG_RELEASE` goes to 2. uboot-orbyt-qemu takes uboot-rockchip's patch directory, as it takes its version and hash, so the emulator's U-Boot is built with the boards' patches.

Alternatives considered: 120 alone ends the merge, but on the VM the `oldconfig` after it, with stdin from /dev/null, wrote 1.1 GB of prompts for the empty `ENV_ADDR_REDUND` in 20 s. Stopping `oldconfig` at the end of its input was a 2023 Linux series, dropped for breaking builds that run make with stdin from /dev/null. OpenWrt's `FAIL_ON_UNCONFIGURED` hack for its kernel's Kconfig is meant for OpenWrt only.

Verification log: the `build/boards` test "A fragment leaves a question for the next" configures a copy of the emulator's prepared U-Boot source as the build does. Without the patches, its merge was still asking after a minute; with 120 alone, the merge ended and the `oldconfig` after it was still asking (2026-10-18, both boards' build trees). With both, it passes on both boards' build trees, and both boards built anew with every U-Boot's `.config`, the boards' and the emulator's, the same as before (2026-10-18).

### build: a host build's stages named after its logs in the time log

Patch: `patches/openwrt/0042-build-time-log-host-build-stages-as-host-stage.patch`, for openwrt/openwrt.

Problem: the build time log (b95b0928ac, "build: add per stage build time profiling") names each stage by its package's directory, the host build's stages as the target build's: "compile" of `package/feeds/packages/rust` is either. A host build logs to `host-compile.txt`, a target build to `compile.txt`, and nothing in the time log says which of them ran. When both run at once, `build-time-report.pl` pairs the begin and end events by stage and name, so each takes the other's.

Why it matters here: the build records a package's UB-indicative warnings from its compile log when its time log has a compile stage for it (release-integrity D8). A host build named alike would have the target log read: one that only packed the package again holds no compiler output, and its warnings would be forgotten.

What the patch does: `include/host-build.mk` names its stages host-prepare, host-configure, host-compile and host-install, as its make targets and logs are named.

Verification log: the unit tests of `toolchain_stages` and `warnings_harvest` on stand-in time logs; on the VM, a board build's time log names the host builds it runs host-* (2026-10-26).

### procd: the trigger commands yet to run

Patch: `patches/openwrt/0043-procd-report-the-trigger-commands-yet-to-run.patch` (adds the procd patch `package/system/procd/patches/101-service-report-the-trigger-commands-yet-to-run.patch`), for procd, carried by openwrt/openwrt until then.

Problem: procd runs its triggers' commands one at a time, each after its trigger's delay, and `ubus call service event` and `reload_config` return once they are queued. One change can queue many, and `reload_config` queues those of every configuration changed since its last run, so a command can start long after its delay; nothing tells when procd has acted on a change.

Why it matters here: config-push judges a service after its reload. Under CI's load uhttpd's reload began 41 s after `reload_config` had returned, behind dae's, ksmbd's, dnsmasq's and others', and the push had accepted a configuration that stopped uhttpd by then (device-integrity D8).

What the patch does: the service object's new method `trigger_commands` lists the commands yet to end, each `delayed` (with the milliseconds left), `queued` behind others, or `running` (with its process). The list is empty once procd has run them all. `PKG_RELEASE` goes to 4.

Verification log: the ops/config-push test "A service that stops with its new configuration" holds a 30 s command ahead of uhttpd's reload.

### build: services disabled in the image

Patch: `patches/openwrt/0046-build-add-TARGET_DISABLED_SERVICES-to-disable-servic.patch`, for openwrt/openwrt.

Problem: `prepare_rootfs` enables every init script of the image except those its third argument names. The image builder passes `DISABLED_SERVICES` there; a build from source passes nothing. A package cannot ship its service disabled itself either: its `postinst` runs before `default_postinst` enables its init scripts.

Why it matters here: honk must not run before a configuration is pushed (its built-in DNS upstream would answer the LAN), and its start-at-boot switch is its rc.d link, as the proxy's page sets it. With honk disabled in the image and its rc.d links kept through upgrades (`files/lib/upgrade/keep.d/orbyt`), a new router starts without it and an upgraded one as it was. A uci-defaults script that disabled it would run again at every firmware upgrade.

What the patch does: `TARGET_DISABLED_SERVICES` in "Target Images", passed to `prepare_rootfs` wherever a build from source prepares a root filesystem (`package/Makefile`, `include/image.mk`). The rootfs cache key reads `.config`, so a changed list builds the root filesystem anew.

Verification log: 2026-11-13, the R4S image has no rc.d link of honk's (`/rom/etc/rc.d`, the transparent-proxy test of the image's template).

### procd: the cgroup of an instance that runs again

Patch: `patches/openwrt/0047-procd-keep-the-cgroup-of-an-instance-that-runs-again.patch`, for openwrt/procd.

Problem: once an instance's process has exited, `instance_exit_done` removes the instance's cgroup and its service's, before it decides whether the instance runs again. A restart (an init script's stop, then a start that comes while the old process is still exiting, which procd turns into a restart of the same instance) and a respawn start the instance again in a cgroup procd creates anew, without what the init script had set on the service's cgroup.

Why it matters here: honk's init pins honk to the big cores through the cpuset of honk's service cgroup and enables the memory controller there for honk's telemetry (honk-datapath D5). On the emulator, after `/etc/init.d/honk restart` with pinning on, `services/honk/cpuset.cpus` read 4-5 while the old honk exited and was empty once the new one ran, on every core (`taskset` 3f).

What the patch does: the cgroups go with the instance only, as `instance_free` already removes them when an instance is deleted. An instance that stopped and stays registered keeps its empty cgroup until it starts again or is deleted, as it already keeps a program attached to it (`instance_set_vrf`).

Verification log: 2026-11-13, procd 6 in the R4S image: the transparent-proxy test of CPU pinning, which turns pinning on and restarts honk, finds honk on the big cores in two runs of the network suite; without the patch it ran on every core.

### procd: a shutdown cancels the boot scripts still running

Patch: `patches/openwrt/0048-procd-cancel-running-boot-scripts-when-shutdown-star.patch` (adds the procd patch `package/system/procd/patches/103-rcS-cancel-the-boot-scripts-still-running-when-the-shutdown-starts.patch`), for openwrt/procd.

Problem: procd runs the boot's `S` scripts and the shutdown's `K` scripts in one runqueue, one script at a time, and `rcS()` set that queue up anew for each run with libubox's `runqueue_init()`, which empties the task lists but keeps the count of running tasks. A shutdown that starts while a boot script still runs therefore starts none of its `K` scripts until that script returns, and nothing ends it before the halt: a boot script that never returns (one waiting for a device that never comes, a loop) keeps the system in procd's shutdown state for good, procd feeding the watchdog meanwhile. A reboot then never completes, whoever asked for it.

Why it matters here: orbyt-ab's trial supervisor turns a hung trial boot into a counted reboot (trial-guards D1), which is exactly a reboot while a boot script hangs. On the emulator, a uci-defaults script looping forever on a trial slot kept the system at `- shutdown -` for the ten minutes the probe watched, the script still running, and the rollback test of a hung boot timed out after 30 minutes on its first trial boot.

What the patch does: `rcS()` cancels what is left of the previous run instead of setting the queue up anew. The scripts not yet started are dropped; the running one gets SIGTERM and, 10 s later, SIGKILL, as a `shutdown` script past its 15 s already does; the shutdown's scripts start once it has ended. Every script of that queue gets the 10 s from SIGTERM to SIGKILL (none is cancelled otherwise), the queue is set up once, as procd's queue of single init scripts (`rc()`) is, and a script dropped before it started closes no output: its pipe was never opened, where the completion closed descriptor 0 for it. `PKG_RELEASE` goes to 6.

Alternatives considered: a forced reboot (`reboot -f`) in orbyt-ab's supervisor once a plain one has not completed in time would leave every other reboot during a hung boot script hanging, and skip the `K` scripts and the unmount; a time limit on `boot` runs would be a new policy, and a first boot's uci-defaults may take minutes.

Verification log: 2026-11-17, the firmware/boot-rollback test of a boot script that hangs during a trial boot. With procd 6, on the emulated R4S and in CI run 43976186041 on both boards, it timed out waiting for the rollback; a probe in the hung script (never committed) found the system at `- shutdown -` from 61 s until 659 s, the script running throughout. With procd 7, each of its three hung trial boots reboots 7 s after the trial's deadline (`- SIGTERM processes -`, `- SIGKILL processes -`, `- reboot -`), the bootlimit is exceeded and slot A confirmed; the R4S's `upgrade` and `boot` suites pass, 44 tests. CI run 44002274413 passed on both boards.

### procd: the script a mount trigger runs named from $initscript

Patch: `patches/openwrt/0051-procd-name-the-script-a-mount-trigger-runs-from-init.patch`, for openwrt/openwrt.

Problem: `_procd_add_mount_trigger` ran `/etc/init.d/$name`, a variable of whoever called it: a trigger an init script registered with it directly, or from a function with a `$name` of its own, ran another script or none.

Why it matters here: the unmount triggers (patch 0035) call it through the same helper as the mount triggers, from init scripts that set `$name` for their own instances.

What the patch does: `_procd_add_mount_trigger` names the script itself, from `$initscript` as `readlink` resolves it, as the mount helpers named it for their call.

Verification log: 2026-10-12, the triggers `procd.sh` builds, with the build tree's host `jshn`: each names its own init script.

### procd: one condition for the mount points of a mount trigger

Patch: `patches/openwrt/0052-procd-one-condition-for-the-mount-points-of-a-mount-.patch`, for openwrt/openwrt.

Problem: the mount helpers passed the mount points of their paths as one argument, joined by newlines, so paths on several mount points gave a single `eq` against the whole list, which no event matched.

Why it matters here: ksmbd's shares and the log can lie on different mount points of the data disk (`/mnt/data` and a mount point inside it), and a service must follow each.

What the patch does: the mount points are separate arguments, split on lines as `procd_get_mountpoints` lists them, which `_procd_add_mount_trigger` turns into one `or` that any of them meets.

Verification log: 2026-10-12, one `or` for two mount points; 2026-10-26, with an fstab of `/mnt/data` and `/mnt/data/media`: one `mount.add` trigger with an `or` of both, and a `mount.remove` trigger for each.

### procd: a mount point with a space in it counted as mounted

Patch: `patches/openwrt/0053-procd-a-mount-point-with-a-space-in-it-counts-as-mou.patch`, for openwrt/openwrt.

Problem: `procd_mountpoints_ready <path>...`, upstream's check since a530a202, tells whether every fstab mount point that holds the paths is mounted. It took a mount point with a space in it for one never mounted: it split the list of mount points on any white space, and compared each with the second field of `/proc/mounts` as the kernel escapes it (`\040` for a space).

Why it matters here: ksmbd leaves a share out unless the mount points its path lies on are mounted (patch packages/0001), and a share path an administrator names may hold a space.

What the patch does: the list is split on lines, once `procd_get_mountpoints` has run, since `config_foreach` splits its list of sections on `IFS`; the field is unescaped, and the mount point reaches awk through the environment, which leaves it as it is.

Verification log: 2026-10-26, `procd_mountpoints_ready` false for a path under a mount point that is not mounted inside one that is (device-integrity D7). The R4S's suites then found the services on the data disk started without it: that version split the list with a newline `IFS`, under which `config_foreach` took the whole list of sections for one and `procd_get_mountpoints` found no mount point, so every path counted as mounted. In a chroot of the R4S's root filesystem with its BusyBox and the VM's `/proc`, the current version: `/mnt/data/shares` not mounted, `/proc/self` mounted, a path no fstab mount point holds mounted, and `/proc/self` with `/mnt/data/logs` not mounted; the awk alone found mount points with a space, a tab and a backslash in `/proc/mounts`' escapes.

### procd: a service acting when a ubus object appears

Patch: `patches/openwrt/0054-procd-let-a-service-act-when-a-ubus-object-appears.patch` (adds the procd patch `package/system/procd/patches/104-service-pass-object-registrations-to-the-triggers.patch`), for procd and openwrt/openwrt.

Problem: procd listens to `ubus.object.add` only to subscribe to the objects services watch; its service triggers never see it, so an init script cannot act when its daemon's object appears. It configures the daemon from the `running` action instead, which procd runs after a start and a respawn but every status query runs too, as qosify's, umdns's and bridger's do, or waits for the object (`ubus wait_for`).

Why it matters here: qosify takes its configuration over ubus once its daemon is up (patch 0006).

What the patch does: procd passes every `ubus.object.add` to the triggers too, and `procd.sh` gains `procd_add_object_trigger <object> <command>...` and `procd_add_reload_object_trigger <object>`, which run a command, or reload the init script, whenever the object of that path appears, after procd's usual reload delay. `PKG_RELEASE` goes to 10.

Verification log: 2026-11-21, the series applies.

### procd: an instance procd stops is not running

Patch: `patches/openwrt/0055-procd-an-instance-procd-stops-is-not-running.patch` (adds the procd patch `package/system/procd/patches/105-instance-report-an-instance-stopped-for-good.patch`), for procd and openwrt/openwrt.

Problem: procd's service list says `running` for an instance as long as its process lives, and an instance procd stops for good, its service deleted, lives on until it exits, up to its term timeout. `procd_running` reads it as running, so an init script that acts on a running service only, as one that restarts it, acts on a service that has just been stopped, and starts it again.

Why it matters here: honk's init restarts a running honk when the data disk is mounted or unmounted, and leaves a stopped one stopped (firmware-hygiene D9); honk can take seconds to shut down, and the R6S's suite found it started again after its stop.

What the patch does: procd reports an instance it stops for good, its process still running, as `stopping`, and `procd_running` counts only an instance that runs and is not stopping. `PKG_RELEASE` goes to 11.

Verification log: 2026-11-21, on the emulated R4S: honk held still (SIGSTOP), the data disk unmounted and honk stopped before procd ran the unmount's command; before the patch honk ran again after its stop, two runs of two.

### binutils: every sanitizer option through its libtool

Patch: `patches/openwrt/0056-binutils-pass-every-sanitizer-option-through-its-lib.patch` (adds the binutils patch `package/devel/binutils/patches/100-ltmain-pass-every-sanitizer-option-through-to-the-link.patch`), for binutils and openwrt/openwrt.

Problem: binutils links its libraries with its own copy of libtool, which passes `-fsanitize=*` to the link but drops the sanitizers' other options, `-fsanitize-trap=*` among them. Unlike other packages it cannot take the build's libtool instead: autoreconf fails on its build system, which is why OpenWrt patches its copy (`PKG_FIXUP:=patch-libtool`).

Why it matters here: in the `ubsan` profile, libsframe, binutils' first library, failed to link for want of libubsan, and patch 0021 stops a package whose libtool drops the options.

What the patch does: binutils' `ltmain.sh` passes every option that starts with `-fsanitize` through, the change patch 0019 makes to libtool. A build without sanitizers is unchanged. Upstream, the patch belongs to the top-level `ltmain.sh` that binutils shares with GCC.

Verification log: 2026-11-22, on the VM, in the R4S's `ubsan` tree: binutils built, its `libbfd`, `libctf`, `libctf-nobfd`, `libdep`, `libopcodes` and `libsframe` with no call into a runtime.

### uhttpd: a reload when a certificate is issued

Patch: `patches/openwrt/0057-uhttpd-reload-when-a-certificate-is-issued.patch`, for openwrt/openwrt.

Problem: uhttpd's init script reloads the server on the ACME wrapper's `acme.renew` event, which restarts the instance when its certificate or key changed, and not on `acme.issue`. A server configured for a certificate that is then issued for the first time, or issued anew after its state was removed, goes on without it, or with the pair it had loaded, until someone reloads it.

Why it matters here: services/certificates requires that LuCI be served with the certificate as soon as it is issued, without a restart by hand (acme-certificates D7).

What the patch does: the init script reloads on `acme.issue` as on `acme.renew`. `PKG_RELEASE` goes to 3.

Verification log: 2026-11-28, on the emulated R4S, before the patch: with `cert` and `key` at the links and nothing in their place, an issuance made the links, and uhttpd, its process unchanged, served the pair it had loaded until `/etc/init.d/uhttpd reload`, after which it served the issued certificate. With the patch a LAN client is served the issued certificate within a minute of the issuance, no reload between ("Served once issued"), and the renewed one after a renewal.

### procd: an instance that keeps its descendants

Patch: `patches/openwrt/0058-procd-let-an-instance-keep-its-descendants.patch` (adds the procd patch `package/system/procd/patches/106-instance-let-an-instance-keep-its-descendants.patch`), for procd and openwrt/openwrt.

Problem: since procd's "service: clean up descendant processes for non-jail instances" (2026-10-15), an instance's exit kills every process in its cgroup, on a restart too, and nothing lets an instance keep them. A server whose sessions are its children, as dropbear's, loses every session whenever it restarts: a change to its configuration made over SSH ends the session that made it.

Why it matters here: config-push applies the private configuration over SSH, service by service, and checks each one after its reload (ops/config-push); the skeleton turns password logins off (`dropbear.uci.tmpl`), which restarts dropbear, and the push ended there, with the services after it never pushed (patch 0059).

What the patch does: procd takes the instance parameter `keep_descendants`, and `procd_set_param` sets it. The processes such an instance leaves in its cgroup stay when its process exits, when procd kills it after its term timeout and when the instance goes, as systemd's `KillMode=process` keeps sshd's sessions; its next run joins the cgroup they are in (patch 0047). A jailed instance's still go. `PKG_RELEASE` goes to 12.

Verification log: 2026-12-10, the series applies and procd's `service/instance.c` compiles; before the patch the R6S's push of the skeleton ended at dropbear (run 48290797563, `ops`: "Connection to 10.0.0.1 closed by remote host"), and the configuration push's suite, whose push changes dropbear's settings, is the patch's check.

### dropbear: the sessions outlive a restart

Patch: `patches/openwrt/0059-dropbear-keep-the-sessions-when-the-server-restarts.patch`, for openwrt/openwrt.

Problem: dropbear's sessions are its children, in its instance's cgroup, and procd kills them when the instance's process exits (patch 0058): every restart of dropbear, as a change to its configuration brings, ends every SSH session. The init script means to stop the listener alone, and closes the sessions at shutdown (`shutdown()`).

Why it matters here: the configuration push turns password logins off over SSH (ops/config-push, the skeleton's `dropbear.uci.tmpl`), and the reload it brings ended the push's own session before the push could check dropbear and go on to the next service.

What the patch does: the init script sets `keep_descendants` on dropbear's instance (patch 0058). `PKG_RELEASE` goes to 3.

Verification log: 2026-12-10, the series applies; the configuration push's suite, which turns password logins off over the push's own SSH session, is the patch's check (run 48290797563 failed there without it).

### build: calls within a package's shared libraries bound at build time

Patch: `patches/openwrt/0060-build-optionally-bind-calls-within-shared-libraries.patch`, for openwrt/openwrt.

Problem: a shared library compiled with `-fPIC` calls a function it exports itself through its symbol table, and the compiler inlines no such call, since another object loaded first, by `LD_PRELOAD`, may define the function anew; under LTO too. A program does not pay for that: GCC binds its calls at build time. So a library whose functions call one another, such as ucode's VM calling the value functions libucode exports, makes an indirect call for each, and LTO inlines none of them. OpenWrt has no option for `-fno-semantic-interposition`, and its optimization flags reach the toolchain's libraries too, where musl keeps `malloc` and its siblings replaceable on purpose.

Why it matters here: the image's shared libraries, libucode, libubox, libubus and libuci among them, serve LuCI, rpcd and the scripts that configure the router (firmware/toolchain, "Calls within a shared library bound at build time").

What the patch does: `CONFIG_USE_NO_SEMANTIC_INTERPOSITION`, off by default, beside `CONFIG_USE_LTO`, which `include/package.mk` turns into `-fno-semantic-interposition` for a package's C and C++. A weak definition stays replaceable, and calls from other objects are resolved at load time as before. A package opts out with `PKG_BUILD_FLAGS:=semantic-interposition`; the toolchain's libraries are built without it, as they are without LTO. A package's prepared stamp hashes the option with the optimization flags' symbols (`TARGET_FLAGS_DEPENDS`, patch 0011), so turning it on or off builds every package anew.

Verification log: 2026-12-12, the R4S's dev profile built with it (on 2a2ab84): every package was prepared anew, a configured package's `CFLAGS` (libnftnl's `config.log`) and the manifest's `package_cflags` end with LTO's flags and `-fno-semantic-interposition`, and the toolchain's record and the kernel's flags have none. libucode came out 6.1 % smaller, libubox 2.3 %. GCC now inlines libmd's `SHA1Update` into `SHA1Pad`, so ucode's digest module, which links libmd's archive, warns twice in `src/sha1.c`; iproute2's `mdb_modify` and ncurses' `_nc_wgetch` no longer warn. The register has the new reviews and lost the two stale ones (quality/undefined-behavior).

### uclient: the peer named before the TLS handshake

Patch: `patches/openwrt/0062-uclient-name-the-peer-before-the-TLS-handshake.patch` (adds the uclient patch `package/libs/uclient/patches/100-uclient-http-name-the-peer-before-the-handshake.patch`), for uclient and openwrt/openwrt.

Problem: uclient names the server for its SNI before `init_fd`, but the peer whose certificate ustream-ssl checks (`set_peer_cn`) only after it, and `init_fd` already runs the handshake's first step. When the server's whole answer is in before the client reads it, that step completes the handshake, and the OpenSSL backend checks the certificate against no name: `valid_cn` stays false, and uclient, which reads it as the handshake ends, fails the request before sending it ("Failed to send request"). Until ustream-ssl caa2501 a client could not name the peer any earlier, as the name was set on the session that init creates; since then the name waits for the session.

Why it matters here: uclient-fetch and the release sync's fetch, through uclient, speak TLS with ustream-ssl's OpenSSL backend since key-exchange D1. A router held up between its hello and its read, as under load, lost a request that way, and the emulated router, slower than the emulated internet's servers, lost every one whose answer came in time (firmware/key-exchange, "A server that takes ML-KEM alone").

What the patch does: uclient calls `set_peer_cn` before `init_fd`. `PKG_RELEASE` goes to 3.

Verification log: 2026-12-24, uclient (33d346a), ustream-ssl (56be6cb) and libubox at OpenWrt's pins, built against OpenSSL 3.5.9 on the host, fetching from `openssl s_server -groups X25519MLKEM768` with a client that sleeps after each write to its socket (an `LD_PRELOAD` stand-in for the emulated router): without the patch "Failed to send request" every time, as on the R6S in run 49119737738; with it the page arrives, and a host name the certificate does not name is refused, slowed or not.

### ustream-ssl: an EOF without close_notify ends the stream

Patch: `patches/openwrt/0063-ustream-ssl-an-EOF-without-close_notify-ends-the-str.patch` (adds the ustream-ssl patch `package/libs/ustream-ssl/patches/100-ustream-openssl-an-EOF-without-close_notify-ends-the-stream.patch`), for ustream-ssl and openwrt/openwrt.

Problem: since OpenSSL 3.0, a peer that closes the connection without a `close_notify` alert makes `SSL_read` fail, where OpenSSL 1.1 returned 0; the mbedTLS backend ends the stream there. With the OpenSSL backend, uclient reports a connection error after a whole body, as from a server that closes right after a response with a `Content-Length`: the error comes before uclient reports the body's end, and takes its place.

Why it matters here: the release sync fetches through uclient (`orbyt-sync`'s `fetch`), with ustream-ssl's OpenSSL backend since key-exchange D1, and the downloads from a server that closes so, as the emulated internet's Releases stand-in does, failed whenever the close came in with the body's end (release/device-sync, run 49119737738: "downloading ... failed").

What the patch does: the OpenSSL backend sets `SSL_OP_IGNORE_UNEXPECTED_EOF` where OpenSSL has it, so that such an EOF ends the stream. A cut body is still told by its framing: uclient fails a body shorter than its `Content-Length` or its chunks. `PKG_RELEASE` goes to 2.

Verification log: 2026-12-24, with the same host build as patch 0062's, from a server that closes without `close_notify`: without the patch uclient-fetch prints the whole body, then "Connection error: Connection failed", and exits 4; with it "Download completed" and 0, slowed or not, and a body cut short of its `Content-Length` still ends in "Connection reset prematurely" and 4.

### ubox: the log's readers respawned

Patch: `patches/openwrt/0064-ubox-respawn-the-log-s-readers.patch`, for openwrt/openwrt.

Problem: the log service starts logd with procd's respawn, but not the `logread` instances that copy the log to a file or to a remote host. One that ends, killed or crashed, stays down until the service is started again or the router restarts; the file or the remote host gets nothing meanwhile, and nothing says so.

Why it matters here: the persistent log is `/mnt/data/logs/messages`, on the data disk, which storage/data-disk requires written continuously while the disk is there; firmware/base-system requires every running service started again when it ends.

What the patch does: both instances are respawned, with procd's defaults. `PKG_RELEASE` goes to 5.

Verification log: 2026-12-14, on the R4S image of the 2026-12-11 release in QEMU with a data disk: the log file's `logread` killed stayed down (`running: false`, exit code 137) and a line logged after it never reached the file; with the init script as the patch has it, a new reader ran within seconds and the next line logged reached the file. The test that kills every running instance is the patch's check (general-tests D4).

### ubox: the log file goes with its mount point

Patch: `patches/openwrt/0065-ubox-let-the-log-file-go-with-its-mount-point.patch`, for openwrt/openwrt.

Problem: the log file is started once its mount point is mounted (patch 0008), but nothing stops its reader when the mount point is unmounted: `logread` keeps the file open and writes on to a filesystem that is gone. When the disk is back, the mount trigger starts the service, which finds the reader running and leaves it be, so the log never reaches the file again until the service is restarted or the router reboots.

Why it matters here: the data disk is a USB disk, which may be pulled out and plugged in again while the router runs, and storage/data-disk requires the logs written to it while it is there.

What the patch does: the unmount of the log file's mount point (procd's unmount triggers, patch 0035) runs a command of the init script's own, `stop_file`, which stops the file's reader, and the mount trigger starts a new one once the mount point is back. A reload, which leaves the log file out while its mount point is not mounted, is not enough: procd runs its triggers' commands one at a time, so on a busy router the unmount's command may run only once the disk is back, behind other services' commands. A reload would then find the mount point mounted and keep the old reader. `stop_file` stops the reader whatever is mounted by then, and the mount's `start`, queued after it, starts a new one. `PKG_RELEASE` goes to 6.

Verification log: 2026-12-14, on the R4S image of the 2026-12-11 release in QEMU: the data disk pulled out (QEMU's `device_del`) and plugged in again left the old reader running, and a line logged after it never reached the file. With the patch's first form, a reload on the unmount, the reader went with the unmount and a new one came with the mount. The fourth CI run of the pull request that brought the patch found that first form failing on the R4S: the reload ran behind other services' commands, once the disk was back. In QEMU, with procd's trigger commands held from before the removal until the disk was back, the reload kept the old reader, writing to the filesystem that had gone, while `stop_file` let a new reader write the line to the disk. Its test is "The data disk back after a removal" (storage/data-disk), which holds procd's trigger commands in the same way.

### toolchain: fortify-headers 3.0.3

Patch: `patches/openwrt/0066-toolchain-fortify-headers-update-to-3.0.3.patch`, for openwrt/openwrt.

Problem: the toolchain's fortify-headers are 1.1, of 2019. They check every `_FORTIFY_SOURCE` level as level 1: each check reads `__builtin_object_size`, which knows only the sizes fixed at compile time, so OpenWrt's choice of level 2 or 3 (`CONFIG_PKG_FORTIFY_SOURCE_2`, `_3`) builds the same code as level 1. OpenWrt updated them to 2.3.3 in October 2025 (6268692bd2bf) and reverted it two weeks later (fbe2ad6c6) for build failures: `FORTIFY_USE_NATIVE_CHK` tested by its value (`-Werror=undef`), a C++ comment in C90 code (ltq-ifxos) and a cast that dropped `const` (`-Werror=cast-qual`, dtc).

Why it matters here: every package is built at `_FORTIFY_SOURCE=3` (firmware/toolchain, "Hardened packages"), which only fortify-headers 3 gives a meaning: a check that also knows the size of a buffer allocated at run time, such as one from `malloc(n)`.

What the patch does: fortify-headers 3.0.3, the current release (2026-11-10). Level 3 reads `__builtin_dynamic_object_size` (GCC 12 and later); level 2 is still level 1. Two of its three patches went upstream in other forms: `ppoll()` is left out when `_REDIR_TIME64` redirects it, and `strings.h` marks its `include_next` with `__extension__`. The third, which keeps `snprintf()` and `sprintf()` from warning `-Wformat-nonliteral` of the format they pass on, is refreshed: 3.0.3 gives the two a format attribute, which does not keep GCC from that warning (GCC bug 110834), and ustream-ssl, libubox and ucode build with `-Werror=format-nonliteral`. 3.0.3 has no `FORTIFY_USE_NATIVE_CHK` and no C++ comment, and its one cast keeps `const`; its tests build from C89 to C17.

Verification log: 2026-12-14, in the cloud, with the toolchain the series builds (GCC 15.3, musl 1.2.6) and the headers on the include path as OpenWrt puts them, with `-I`, so that their own warnings count: a program using every fortified header compiles at levels 1 to 3, from `-std=c89` to `gnu23`, with and without `_GNU_SOURCE`, at `-O2` and at `-O3 -flto`, under `-Wall -Wextra -Wformat=2 -Werror=format-nonliteral -Wcast-qual -Wundef -Werror`, and fails at `snprintf()` without the refreshed patch; `-Wpedantic` warns of `bcopy()` and `bzero()` returning their void call, as it did of 1.1. C++ from `-std=c++11` to `c++23` compiles at every level under `-Wall -Wextra -Wformat=2 -Werror`, and at level 3, not 2, a `memcpy()` into `malloc(n)` is checked against `n` in C and C++. The mirror hash is that of OpenWrt's download run as a regular user, as CI runs it; made the same way, fortify-headers 1.1's and libocispec's hashes of the trees come out as upstream wrote them. The R4S's build of the ci profile stopped at ustream-ssl without the refreshed patch.

### ucode: an empty vector written without a null pointer

Patch: `patches/openwrt/0067-ucode-write-an-empty-vector-without-a-null-pointer.patch` (adds the ucode patch `package/utils/ucode/patches/130-program-write-an-empty-vector-without-a-null-pointer.patch`; `PKG_RELEASE` goes to 3), for github.com/ucode-lang/ucode, carried by openwrt/openwrt until then.

Problem: the bytecode writer's `_write_vector()` hands an empty vector's entries, a null pointer, to `fwrite()`, which is declared to never take one, whatever the count: undefined behavior. GCC 15's `fwrite()` builtin is `nonnull`, so UBSan checks the call; GCC 16 no longer checks it for a count of zero.

Why it matters here: a program loaded from stripped bytecode has one source, `[no source]`, whose line info is empty, and `ucode -c` of such a file writes the debug information back. So it died on each of LuCI's sixteen precompiled templates, and the `ubsan` profile's first CI run failed on both boards ("The image's ucode programs compile", firmware/base-system).

What the patch does: the entries are written only when there are any, as `write_vallist()` already does for its data. The bytes written are the same.

Verification log: 2026-12-14, ucode at OpenWrt's pin (dfc64d41) built natively by GCC 15.3 with `-fsanitize=undefined`: `ucode -c -T` of the image's sixteen templates failed at `program.c:229` without the patch and passed with it, and each output, and that of a module (`-cmodule`), is byte for byte that of the unpatched ucode built by GCC 16. See also the `ubsan` run in `docs/undefined-behavior.md`.

### toolchain: fortify-headers trap a sprintf to a full buffer

Patch: `patches/openwrt/0068-toolchain-fortify-headers-trap-a-sprintf-to-a-full-b.patch` (adds the fortify-headers patch `toolchain/fortify-headers/patches/100-stdio-trap-a-sprintf-to-a-full-buffer.patch`), for fortify-headers, carried by openwrt/openwrt until then.

Problem: since 5ac7e1b ("Avoid overflow warnings in {v,}sprintf", April 2026), fortify-headers' `sprintf()` and `vsprintf()` bound the write by `__builtin_object_size` type 2, the least room the buffer can have, and call the unchecked function when that is 0. Type 2 is 0 for an unknown buffer, but also for a known one with no room left: `sprintf(buf + sizeof buf, "%d", 1)` compiles to a plain call of `sprintf()`, with a `-Wformat-overflow` warning alone, at every level. GCC also finds that call on the paths where it knows the room is gone and warns `-Warray-bounds` of it.

Why it matters here: mbedtls 3.6.8's `programs/ssl`, built with `-Werror`, failed so at level 3 (the NSS key log line of `ssl_test_common_source.c`, `sprintf()` in a loop into `char[200]`), and with it the R4S's first build at hardening-baseline's flags; the check should trap where the write cannot fit.

What the patch does: when the least room is 0, the functions trap if the most room, type 0, is 0 too; type 0 is `(size_t)-1` for an unknown buffer, which keeps the unchecked call. A test of each function writes at the end of a buffer. fortify-headers' `PKG_RELEASE` goes to 2.

Verification log: 2026-12-14: fortify-headers' own runtime tests, built with the series' toolchain (GCC 15.3, musl) for aarch64 and run in qemu-user, pass at levels 1 to 3 with the patch, the two new ones among them, which fail without it (the same 7 tests do not build either way, for `-Wstringop-truncation` under `-Werror`). The patch applies to the release tarball after the refreshed one without fuzz, and the headers pass 0066's compile checks. mbedtls' `ssl_client2.c` compiles with the patched headers, with the command that failed; `sprintf()` and `vsprintf()` to the end of a buffer compile to a trap, to an unknown pointer to the plain call.

### ncurses: 32-bit numbers read without a signed shift overflow

Patch: `patches/openwrt/0071-ncurses-read-32-bit-numbers-without-a-signed-shift-o.patch` (adds the ncurses patch `package/libs/ncurses/patches/100-tinfo-read-32-bit-numbers-without-a-signed-shift-overflow.patch`; `PKG_RELEASE` goes to 3), for ncurses, carried by openwrt/openwrt until then.

Problem: `convert_32bits()` in `ncurses/tinfo/read_entry.c` puts each number of an entry in the extended number format together from its four bytes as `ch << (8 * j)`, with `ch` an `unsigned char` promoted to `int`. Shifted by 24, a byte of 0x80 or more makes a value no `int` holds: undefined behavior. An absent number (-1) and a cancelled one (-2) have such a byte, and tic writes an entry in that format whenever one of its numbers exceeds 32767, as xterm-256color's `pairs#0x10000` does. The snapshot of 2026-11-07 reads them the same way.

Why it matters here: the web terminal sets `TERM=xterm-256color`, and its login shell, zsh, reads that entry through libncursesw. Under UBSan the shell died at each login, on both boards ("The system's login before the shell", services/web-terminal), and so does every program that reads such an entry: tic, tput, any curses program.

What the patch does: the byte is shifted as an `unsigned` and the result converted to the number's type, as the 16-bit reader does with its sign mask. The numbers read are the same.

Verification log: 2026-12-14, ncurses at OpenWrt's pin (snapshot 20260801) built natively by GCC 15.3 with `-fsanitize=undefined -fsanitize-trap=undefined`, wide and with extended colors, as OpenWrt configures it: without the patch tic died installing the terminal database, and `tput -T xterm-256color colors` died; with it tic installed the database, tput printed 256 colors and 65536 pairs, and `infocmp -x -1` of xterm-256color, xterm, linux, screen-256color, tmux-256color and vt100 printed what an uninstrumented build prints. The `ubsan` run 49257900639 named the function, `convert_32bits+0xac`.

### rust: target links with the sanitizers their C is compiled with

Patch: `patches/openwrt/0073-rust-link-target-artifacts-with-their-C-s-sanitizers.patch`, for openwrt/openwrt.

Problem: a crate that builds C, as libsqlite3-sys and aws-lc-sys do with cc-rs, compiles it with `TARGET_CFLAGS`, and the C links into the target artifact through the target's compiler. OpenWrt's package build gives a link the sanitizer options of `TARGET_CFLAGS` (`TARGET_LDFLAGS`, patch 0017), but a Rust package's link takes only the `-z` options of `TARGET_LDFLAGS`.

Why it matters here: in the `ubsan` profile, honk-core, which links SQLite and aws-lc under LTO, failed to link: the link expanded their checks without `-fsanitize-trap`, as calls into libubsan, which the musl toolchain does not have.

What the patch does: `rust-values.mk` passes the sanitizer options of `TARGET_LDFLAGS` to the target's link as well. A build without sanitizers is unchanged.

Verification log: 2026-11-22, on the VM, on the packages feed's Rust of the time: the R4S's whole `ubsan` build stopped at honk-core's link, with undefined `__ubsan_handle_*` referenced thousands of times from SQLite and aws-lc; on 2026-11-23, with the same options passed, it passed, with no call into a runtime in the root filesystem (the build's own check).

2026-12-24, on OpenWrt's `rust-values.mk`: with the `ubsan` profile's options, honk's link gets `-fsanitize=undefined -fsanitize-trap=undefined`; without them, neither.

### rust: target crates compiled as the target's C, for its level and CPU

Patch: `patches/openwrt/0074-rust-compile-target-crates-at-the-C-s-level-and-CPU.patch`, for openwrt/openwrt.

Problem: OpenWrt compiles every target crate, and the standard library, at `opt-level=z`, whatever the configuration's optimization flags say, and its environment variable overrides the crate's own release profile; it names no CPU, so rustc compiles for the architecture's baseline. It also drops the places a panic names and most of what `{:?}` prints, for size. A build that compiles its C at `-O3` for its board's cores (`-mcpu=cortex-a72.cortex-a53+crypto`) gets Rust binaries optimized for size, for any core.

Why it matters here: honk carries every proxied connection, and would be built for size against its own profile's `s`; einat, netavark and aardvark-dns the same (firmware/toolchain, "Rust packages compiled as the C packages"). honk's log is also where a panic of its is read.

What the patch does: the opt-level is the last `-O` of `CONFIG_TARGET_OPTIMIZATION` and `CONFIG_EXTRA_OPTIMIZATION`, by rustc's name: 0 to 3 as they are, 3 for `-Ofast`, 1 for `-Og` and `-O`, z for `-Os`, `-Oz` and no level at all, so that the default configuration builds as before. On aarch64, `-Ctarget-cpu` is the last `-mcpu`'s core, the LITTLE one of a big.LITTLE pair, which LLVM does not name, which GCC schedules for too and whose instructions the big core runs; GCC's feature modifiers become target features of their names, crypto being aes and sha2, and `generic` adds nothing. The options that give up what a program prints go with z alone.

Verification log: 2026-12-24, the derivation evaluated for nine sets of flags: `-Os ... -O3 -mcpu=cortex-a72.cortex-a53+crypto` gives level 3, `-Ctarget-cpu=cortex-a53` and the features aes and sha2; upstream's default gives z and no CPU. With the R4S's configuration, honk's build and the standard library's hand cargo the same; with the R6S's, `cortex-a55`.

### rust: an option to unwind on a panic

Patch: `patches/openwrt/0075-rust-add-an-option-to-unwind-on-panic.patch`, for openwrt/openwrt.

Problem: OpenWrt builds its Rust packages and the standard library to abort on a panic unless `CONFIG_DEBUG` is set, which adds debug information and changes the C packages' flags with it. A program written for Rust's default, unwinding, loses what it does with a panic: one that catches it at a connection's edge goes down whole.

Why it matters here: honk catches a panic at a connection's edge (`catch_unwind`), so that a fault in one connection ends that one; aborting would end the proxy with every connection it carries.

What the patch does: `CONFIG_RUST_PANIC_UNWIND`, which builds the packages and the standard library to unwind, with their unwind tables. It is off by default, but with `CONFIG_DEBUG`, which unwinds as before.

Verification log: 2026-12-24, with `config/toolchain.seed`, honk's build and the standard library's hand cargo `panic=unwind`, and without the option `abort`, as upstream.

### procd: a signal during a jail's set-up

Patch: `patches/openwrt/0076-procd-a-signal-during-a-jail-s-set-up-does-not-stall.patch` (adds the procd patch `package/system/procd/patches/107-jail-read-the-child-s-first-word-through-a-signal.patch`), for procd.

Problem: ujail waits for its child's first word in a plain `read()`. A signal that comes in that moment, which ujail passes on to the child, interrupts the `read()`; ujail takes the child for ended and waits for it to exit, while the child waits for ujail's answer. Neither goes on: the service's program never runs, and procd, which sees ujail live, lists the instance as running and does not start it again. OpenWrt's dnsmasq has met it: "leaves a process that listens on nothing until the next restart" (73fb6cc, 2026-12-04), and since then its init script does not signal an instance that the same reload has started. Two reloads in a row still do.

Why it matters here: dnsmasq serves the LAN's DHCP and DNS. Since OpenWrt's 59fcabd (2026-12-14) it is configured once the interfaces are up, by one of the reloads that the interfaces and the DHCP probes bring after boot, and the next of them signals it. A router whose dnsmasq hangs there boots without DHCP and DNS on the LAN.

What the patch does: ujail reads the word with `xread_byte()`, which tries again after a signal, as the handshakes around it already are read. `PKG_RELEASE` goes to 13.

Verification log: 2026-12-24, ujail built for the cloud's x86-64. With the child's first mount held back and a SIGHUP sent meanwhile, both processes hang without the patch, in `wait4()` and `recvmsg()`, and a SIGTERM hangs them too; with it the program runs after the SIGHUP, and the jail ends after the SIGTERM. A SIGHUP at a random moment of the first 7 ms hung 5 of 250 jails without the patch and none of 250 with it. The failure it explains: build 51619270320, R6S `containers`, where no LAN client got a lease for the 180 s the test waits after a reboot. `tests/firmware/test_base_system.py` signals dnsmasq as it starts, on both boards.

### fstools: the RAM overlay when the disk's cannot be mounted

Patch: `patches/openwrt/0077-fstools-use-the-RAM-overlay-when-the-mount-fails.patch` (adds the fstools patch `package/system/fstools/patches/102-libfstools-use-the-RAM-overlay-when-the-mount-fails.patch`), for git.openwrt.org/project/fstools, carried by openwrt/openwrt until then.

Problem: `mount_overlay()` falls back to an overlay in RAM when it cannot switch to the overlay on the disk, but returns when it cannot mount that at all. The root then stays the read-only image: no init script can write its configuration, and the system comes up without a network, where only a console tells why.

Why it matters here: the overlay is F2FS on an SD card or eMMC, which a worn or failing card can leave beyond a mount. The router then still has its LAN with the image's defaults, and a trial that ends so is refused by the health check, which asks for an overlay on the disk (failure-paths D2, D3).

What the patch does: a failed mount ends in the RAM overlay as a failed switch does, with a message of its own. `PKG_RELEASE` goes to 4.

Verification log: 2026-12-24, `mount_overlay()` built for the host and run as the root of a small read-only system in a mount namespace, on a device that says it holds F2FS and does not: without the patch the root stayed read-only; with it the root is `overlayfs:/tmp/root` and takes files.

### procd: a service's triggers set before its instances

Patch: `patches/openwrt/0078-procd-let-a-service-set-its-triggers-before-its-inst.patch`, for openwrt/openwrt.

Problem: `procd.sh` sends a service's triggers with its instances, once `start_service` is done. A `start_service` that looks at what the triggers watch, as one that leaves an instance out while the mount point of its files is not mounted, misses a change between its look and that message: the event finds no trigger, and the instance stays out until something else starts the service. A first start has that gap, and so has every restart, which deletes the triggers.

Why it matters here: the log file and the shares wait for the data disk this way (patches 0008 and packages 0001), a USB disk that comes up while the boot starts the services.

What the patch does: `procd_set_triggers` sends the triggers alone, which procd takes without touching the instances. A `start_service` that calls it first sees a change before the call for itself, and one after it fires the trigger, whose command waits behind the init script's lock and looks again. `PKG_RELEASE` goes to 14.

Verification log: 2026-12-24, with procd and ubusd built for the host and the init scripts under busybox: a disk mounted while the log service or ksmbd's looks at its mount points is picked up by the trigger's command; without the call neither service noticed it.

### uhttpd: a certificate that came meanwhile is kept

Patch: `patches/openwrt/0079-uhttpd-keep-a-certificate-that-came-while-it-made-it.patch`, for openwrt/openwrt.

Problem: the init script makes a self-signed pair when it finds none where `cert` and `key` point, which takes up to seconds, then moves it there, whatever has come to stand there meanwhile. An ACME client that links the certificate it was just issued loses the links, and the server presents the self-signed pair until the next renewal, some two months later.

Why it matters here: a first configuration push names the certificate for LuCI and asks for its issuance at once (services/certificates).

What the patch does: once the pair is made, the script looks again, and drops it if there is one. `PKG_RELEASE` goes to 4.

Verification log: 2026-12-24, `generate_keys` under busybox with a generator that takes a second and the links made meanwhile: without the patch both links were replaced by the self-signed pair; with it they stay.

### dnsmasq: on at once when nothing listens at a server

Patch: `patches/openwrt/0080-dnsmasq-go-on-at-once-when-nothing-listens-at-a-serv.patch` (adds the dnsmasq patch `package/network/services/dnsmasq/patches/250-Go-on-at-once-when-nothing-listens-at-a-server.patch`), for dnsmasq, carried by openwrt/openwrt until then.

Problem: dnsmasq connects the UDP sockets of its queries, so the kernel hands it the ICMP error of a server whose DNS service is down. OpenWrt's patch 036 reads that error, to end a busy loop, and drops it. The client waits until it asks again, 5 s with glibc's resolver, and with `strict-order` only that second query goes to the next server. With `strict-order` a client also hears nothing when the last server replies with REFUSED or SERVFAIL: `forward_query()` finds no server to go on to and frees the query.

Why it matters here: orbyt-dns puts the proxy backend's resolver first, with `strictorder`, and the WAN's resolvers behind it. While the backend was stopped, or on its way up, each new name cost the LAN that wait (network/dns, "Fall back to upstream DNS without the proxy").

What the patch does: the ICMP error is the server's reply, REFUSED, to every query sent from the socket, and takes the way such a reply takes: with `strict-order` the query goes to the next server, otherwise to all of them, and the last refusal goes to the client. With `strict-order` the last server's REFUSED or SERVFAIL goes to the client too. A refusal that comes after dnsmasq has gone on to another server changes nothing. When all of dnsmasq's sockets for queries are in use (at most 64), queries share them, and an error counts for each query sent from its socket. A forged ICMP error has to name the query's random source port. Sockets with a fixed source, as with `query-port`, are not connected and get no error: there the client's second query moves on, as before. `PKG_RELEASE` goes to 29.

Verification log: 2026-12-24, in a network namespace, with stub servers on loopback, dnsmasq 2.93 with OpenWrt's patches built with and without this one, and with DNSSEC compiled in and out. A single query under `strict-order` with a dead server before a live one timed out before and takes 20 to 30 ms, dig's own start included; a dead server alone, two dead ones, and a last one that replies REFUSED timed out and give REFUSED. Without `strict-order` and with `all-servers`, a live server's answer comes as before, and dead ones alone give REFUSED. Of 400 names asked at once, each query that reached dnsmasq was answered within 20 ms, with 9 file descriptors open afterwards instead of 266. dnsmasq used no CPU time after any of them. The kernel there has no IPv6, whose ICMP error the kernel reports in the same way (`ECONNREFUSED`).

### firewall4: a stop that leaves other programs' tables

Patch: `patches/openwrt/0081-firewall4-a-stop-leaves-other-programs-tables.patch` (adds the firewall4 patch `package/network/config/firewall4/patches/100-init-stop-with-fw4-s-own-table-alone.patch`), for firewall4.

Problem: the firewall's init script stops with `fw4 flush`, which deletes every table of nftables, and its start brings back fw4's alone. After a stop and a start, as from LuCI's Startup page, what other programs keep in nftables is gone until each of them starts again. A restart and a reload touch fw4's table alone.

Why it matters here: einat's wrapper keeps the table that spares einat's traffic the masquerade, sing-box the ones that redirect the LAN's TCP to it, and netavark the containers' translation, each for as long as it runs. Without einat's, the LAN lost full cone while everything said it was up.

What the patch does: the init script stops with `fw4 stop`, which deletes the table that a start brings back. `PKG_RELEASE` goes to 2.

Verification log: 2026-12-24, `fw4` run in a network namespace that had a table of fw4's name, one of einat's and one of netavark's: `flush` left none, `stop` left the other two.

### kernel: conntrack's counts zeroed only once they are in the message

Patch: `patches/openwrt/0082-kernel-lose-no-conntrack-counts-in-a-zeroing-dump.patch` (adds the kernel patch `target/linux/generic/pending-6.18/709-netfilter-ctnetlink-lose-no-counters-in-a-zeroing-dump.patch`), for netfilter's nf.git, carried by openwrt/openwrt until then.

Problem: a dump of the connection table can zero each connection's counters as it returns them (`IPCTNL_MSG_CT_GET_CTRZERO`). ctnetlink zeroes them before it knows that they fit in the message it fills. Where they do not, or something after them does not, the connection's entry is taken back and dumped again in the next message, with counters that read zero by then: what they held is lost.

Why it matters here: nlbwmon counts each LAN device's traffic with such a dump, every 30 s. The bytes of a connection whose entry meets a message's end are counted for no one, up to 30 s of a download. The larger the table, the more ends there are.

What the patch does: the counters are zeroed only when those of both directions fit, and they come last in the entry, so that nothing after them can fail. An entry that does not fit is dumped in the next message with its counts whole. A reader finds the same attributes, the counters after the others.

Verification log: 2026-12-25, Linux 6.18.68 built for user mode (`ARCH=um`), a table filled over loopback, read, and read again with zeroing into 16 KiB. With 200 to 820 new connections, half of them IPv6, 23 of 30 dumps lost the counts of one to five connections without the patch, and none of 30 with it; with 60 to 109 IPv4 ones, UDP and TCP, 36 of 98 without it and none of 98 with it. It is the likely cause of build 51687971048's failure, R4S `honk-services`, where a download of 1 MiB was not counted for its device in 120 s. `tests/services/traffic_accounting/test_counts.py` counts 800 connections at once, on both boards.

### procd: data that a restarted instance drops

Patch: `patches/openwrt/0083-procd-announce-data-that-a-restarted-instance-drops.patch` (adds the procd patch `package/system/procd/patches/108-instance-announce-data-that-a-restarted-instance-drops.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until then.

Problem: an instance's data, such as the firewall rules its service needs, is announced when procd parses an instance and when it frees one (`service.data.update`, on which the firewall reloads). When an instance is updated, procd announces what changed only if the process runs on. One that restarts for the change, or that is started again while it still stops, as `restart` does, takes the new data without a word on the old. A rule that the service no longer has stays in the firewall until something else reloads it.

Why it matters here: einat's instance carries the rule that accepts the packets einat marks. Configured to mark nothing, einat has no rule, and the firewall kept the old one.

What the patch does: changed data is announced whatever becomes of the process. `PKG_RELEASE` goes to 15.

Verification log: 2026-12-25, procd and ubusd built for the host, with a service whose instance has a firewall rule or none and another that logs what a reload of the firewall reads: without the patch, a restart and a reload that drop the rule are followed by no reload; with it, by one that reads no rule. The other changes, of the data alone, a new rule, a stop, reload it as before. Found by build 51707275022, R4S `network`: `tests/network/test_nat.py` waits for the rule to go once the mark is 0.

### ubus: the hello read through a signal

Patch: `patches/openwrt/0084-ubus-read-the-hello-through-a-signal.patch` (adds the ubus patch `package/system/ubus/patches/100-libubus-read-the-hello-through-a-signal.patch`), for git.openwrt.org/project/ubus, carried by openwrt/openwrt until then.

Problem: a program that connects to ubus reads ubusd's hello in a plain `read()`. A signal that comes before ubusd has answered interrupts it, and the connection fails, though the bus is there. A program that takes its signals before it connects then ends: ujail with "Connection to ubus failed", dnsmasq with "UBus error".

Why it matters here: both start dnsmasq, which serves the LAN's DHCP and DNS and is reloaded several times while the interfaces come up after boot. A reload that meets the moment leaves the LAN without them until procd starts dnsmasq again 5 s later. The busier the router, the longer ubusd takes to answer and the likelier the moment.

What the patch does: the hello is read again after a signal, as libubus reads every message after it. `PKG_RELEASE` goes to 2.

Verification log: 2026-12-26, libubus, ubusd and ujail built for the cloud's x86-64, ubusd stopped (SIGSTOP) while a jail starts, the jail sent a SIGHUP, ubusd let go on: without the patch none of 20 jails ran its program, with it all did. `tests/firmware/test_base_system.py` does the same on both boards.

### procd: a change at the end of a value

Patch: `patches/openwrt/0085-procd-see-a-change-at-the-end-of-a-value.patch` (adds the procd patch `package/system/procd/patches/109-utils-compare-the-whole-of-a-list-s-attributes.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until then.

Problem: procd restarts an instance whose configuration changed. `blobmsg_list_equal()`, which compares its environment, limits, jail mounts, network devices and data, takes the length of an attribute's data but compares from the attribute's header on, and so never looks at the last 4 bytes. A value that changes within its last characters, its length the same, counts as unchanged: the instance runs on with the old one, and procd lists the new.

Why it matters here: a mount that goes from read-only to writable, a limit, or a port in a variable is such a change. The service looks configured and is not, until something restarts it.

What the patch does: the attributes are compared whole, with `blob_attr_equal()`, as the command is. `PKG_RELEASE` goes to 16.

Verification log: 2026-12-26, procd built for the cloud's x86-64, an instance whose variable goes from 71 to 72: without the patch its process runs on with 71, with it a new one runs with 72; the same configuration given again leaves the process alone in both. `tests/firmware/test_base_system.py` checks it on both boards.

### procd: crashes from before a start

Patch: `patches/openwrt/0086-procd-count-no-crashes-from-before-a-start.patch` (adds the procd patch `package/system/procd/patches/110-instance-count-no-crashes-from-before-a-start.patch`), for git.openwrt.org/project/procd, carried by openwrt/openwrt until then.

Problem: procd gives an instance up once it has crashed more often than its retries allow, 5 by default, with no run of an hour in between. The count stays when the instance is started again or restarted with a new configuration. One that was given up, repaired and started again is given up at its next crash, and one that is restarted often collects the crashes of an hour, however far apart.

Why it matters here: a service that is given up stays ended until the next boot or until someone starts it. dnsmasq is reloaded with every change of the interfaces.

What the patch does: a start or a restart that procd is asked for counts from nothing. An unchanged instance that runs on keeps its count, so that a service that keeps crashing is still given up. `PKG_RELEASE` goes to 17.

Verification log: 2026-12-26, procd built for the cloud's x86-64, an instance that ends at once: it is given up after 6 crashes; started again, it is given up at its first crash without the patch and tried 5 times more with it. `tests/firmware/test_base_system.py` checks it on both boards.

## The packages series

### ksmbd-tools: shares on a disk that is not mounted

Patch: `patches/packages/0001-ksmbd-tools-share-only-what-is-mounted-start-once-it.patch`, for openwrt/packages.

Problem: ksmbd's init script shares every configured path whether or not the disk it belongs on is mounted. A share on a USB disk that is late or absent then shares the empty directory underneath, on the router's flash: what clients write there fills the flash, and disappears from view once the disk is mounted over it. Nothing starts the service again when the disk arrives, and nothing withdraws a share whose disk is unmounted while the service runs.

Why it matters here: the shares are on the data disk, a USB disk that may be late or absent, and services/file-sharing requires that no share be offered from underneath it (device-robustness D1).

What the patch does: `smb_add_share` leaves a share out unless every fstab mount point its path lies on is mounted (`procd_mountpoints_ready`, patch 0035). `service_triggers` adds a reload trigger per share path for the mount, and one for the unmount (procd's unmount helpers, patch 0035), so the mount brings the share and the unmount takes it away: `mount.remove` follows the unmount (patch 0036), and `/proc/mounts` tells the reload what went. The triggers are set before the service looks at the mount points (`procd_set_triggers`, patch 0078), so a disk mounted in between is not missed; `service_triggers` reads the interfaces itself for that. A start with every share waiting stops a running server and starts nothing. Shares on no fstab mount point are unaffected. `PKG_RELEASE` goes to 4.

How this project uses it: the share `shares` lies on the data disk, whose fstab entry exists from the first boot (r4s-services D2).

Verification log: 2026-09-29, in the emulator ksmbd stays down without the data disk and starts when it is plugged in (`tests/services/file_sharing/test_shares.py`). With patches 0035 and 0036, the data disk removed while the service runs stops it, port 445 included, and its return brings the shares back (the file-sharing test "Data disk removed while sharing", both boards). The file-sharing tests "Data disk removed while an unmount script runs" and "Share within a disk within another" check a reload asked for while the unmount waits and the nested mount points (device-integrity D7).

### bash: six places of undefined behavior

Patch: `patches/packages/0004-bash-fix-the-undefined-behavior-of-six-places.patch` (adds the package patches `100` to `105`), for bash (bug-bash@gnu.org, git.savannah.gnu.org/git/bash.git).

Problem: the review of bash 5.3's warnings at `-O3` (docs/undefined-behavior.md) found five faults behind them and one next to them, none fixed in bash's devel branch (1c20880e, 2026-09-23):
- `make_command` clears every command's flags through a `SIMPLE_COM` pointer, larger than the group or subshell structure it points to (`-Warray-bounds`).
- `parse_comsub` restores `extglob` from a local it never set, when parsing a command substitution changes the compatibility level, as a `PS2` that assigns `BASH_COMPAT` does.
- `array_value_internal` goes on with an array that expanding its subscript (`${ unset A; ...; }`) unset, freed or gave another type: it reads freed memory, and at `-O3` the shell crashed, or an index it never computed.
- `split_at_delims` leaves the word counts unset for a string of whitespace delimiters, and programmable completion sets `COMP_CWORD` from an indeterminate value.
- `do_redirection_internal` restores a word's flags from a variable never set, when expanding the word turns posix mode on (`${POSIXLY_CORRECT:=...}`).
- `pushd --9223372036854775808` overflows a subtraction.

Why it matters here: bash is in every image, and `-O3` is free to exploit any of them.

What the patches do: one patch per fault, each the smallest change that removes it. `array_value_internal` looks the array up again after each expansion of its subscript and expands to nothing when its type changed; `pushd` checks the offset before it subtracts. The others store what they left unset, or keep what they read twice.

Verification log: 2026-10-05, on the VM, with the R6S's `-O3` build run through the image's musl loader. The array whose subscript unsets it and makes it indexed expands to nothing, in a function and at global scope, where the unpatched shell printed another element or crashed; arrays, groups, subshells, functions, posix mode through a redirection word, and `pushd` with `--9223372036854775808` and `--1` behave as before or fail with bash's own errors. The interactive cases (`PS2`, completion) were not run.

### netavark: aardvark-dns in a cgroup of its own without systemd

Patch: `patches/packages/0009-netavark-give-aardvark-dns-its-own-cgroup-without-sy.patch` (adds the netavark patch `010-aardvark-run-aardvark-dns-in-a-cgroup-of-its-own-without-systemd.patch`), for netavark, carried by openwrt/packages until then.

Problem: netavark starts aardvark-dns, the DNS server of a network with DNS enabled, when a container on it needs one, and aardvark-dns then outlives that run of netavark and serves every container of its networks until the last one goes. With systemd it runs in a scope of its own (`systemd-run --scope`); without systemd it stays in the cgroup of whatever ran netavark. procd's 39b5aac8c1 (2026-10-18, in OpenWrt's procd of the pins of 2026-10-25) kills what a service leaves in its cgroup once the service's main process exits, as OpenRC's `rc_cgroup_cleanup` does when a service stops. aardvark-dns then died with the first service that ran a container and ended, its pid file staying behind. The next run of netavark that removed the network's last container found no process behind the pid file, started aardvark-dns on a configuration without a container, which exits at once, and failed: `aardvark-dns failed to start: Error from child process`.

Why it matters here: podman's default network, which orbyt-containers' Pods join, has DNS enabled. `orbyt-containers serve` runs as a procd instance that ends once its Pods run. On the R4S, aardvark-dns ran in `/services/orbyt-sync/instance1`, when the release sync still fetched in a container (until honk-router-traffic), and was gone once orbyt-sync had ended; stopping the app Pod then failed (2026-10-26). The Pods' own service leaves it behind the same way.

What the patch does: on the cgroup v2 hierarchy, a rootful netavark without systemd has aardvark-dns join a cgroup of its own, `/sys/fs/cgroup/aardvark-dns`, made when it is missing, between fork and exec, so that the daemon it forks runs there too. podman moves conmon and the containers into `libpod_parent` the same way. A rootless netavark has no say over the hierarchy and leaves aardvark-dns where it is. `PKG_RELEASE` goes to 3.

Verification log: without the patch, on the R4S, aardvark-dns ran in `/services/orbyt-sync/instance1`, was gone with orbyt-sync, and stopping the app Pod failed as above. With it, the services/containers tests passed on the R4S, "A service's container ended" among them (device-integrity): after orbyt-sync ended, the app Pod stopped and started again, and aardvark-dns answered its name (2026-10-26). Since honk-router-traffic the release sync runs no container, and the test's service is the Pods' own ("The Pods' service ended").

### ddns-scripts: the password off awk's and sed's command lines

Patch: `patches/packages/0019-ddns-scripts-no-password-on-awk-s-or-sed-s-command-l.patch`, for openwrt/packages.

Problem: the updater's functions put a service's password among a process's arguments, which every local user can read in `/proc`, although `/etc/config/ddns` is root's alone. `urlencode` hands awk its string as `-v str=...`: the password at every start, and every line the log file takes, the dump of the section's options with the password among them. `write_log` then masks the password in that line with `sed`, the encoded password as its pattern. Both run for every provider, many times a minute while a service logs.

Why it matters here: the Cloudflare API token that updates the WAN's records may edit the zone's DNS, and services/dynamic-dns requires that it appear in no process's arguments (dynamic-dns D4).

What the patch does: `urlencode` gives awk the string in its environment (`ENVIRON`), which only root can read, and the same awk masks the password in a log line, replacing it as it is written. A password with a backslash is thereby encoded as it is, where `-v` interpreted escapes, and one with a character special to `sed` is masked. `PKG_RELEASE` goes to 7.

Verification log: 2026-11-28, on the emulated R4S, awk and sed recording their arguments through an update (`tests/services/test_dynamic_dns.py`, "No process's arguments"): before the patch awk's arguments held the token, as `-v str=<token>`.

### ddns-scripts: Cloudflare's headers in a file

Patch: `patches/packages/0020-ddns-scripts-cloudflare-pass-cURL-its-headers-in-a-f.patch`, for openwrt/packages.

Problem: the Cloudflare provider puts the API token, or the account's e-mail address and global key, on cURL's command line as `--header` arguments, where every local user can read them in `/proc` for as long as the request runs.

Why it matters here: as for patch 0019: the token must be in no process's arguments (dynamic-dns D5).

What the patch does: before each request the provider writes the headers to `<run directory>/<section>.hdr`, readable by root alone, cURL reads them from it (`--header @file`, cURL 7.55), and the provider removes the file after the request. The command line it logs names the file. An updater killed during a request leaves the file, root's alone on the run directory's tmpfs, until its next request writes it anew. `PKG_RELEASE` goes to 8.

Verification log: 2026-11-28, on the emulated R4S, the stand-in for Cloudflare's API holding its answer (the same test): before the patch cURL's command line held the token while the request waited.

### acme-acmesh: the request headers off curl's command line

Patch: `patches/packages/0022-acme-acmesh-keep-request-headers-off-curl-s-command-.patch`, for openwrt/packages; the patch it adds to acme.sh, `net/acme-acmesh/patches/100-curl-take-the-request-headers-from-a-file.patch`, is meant for acme.sh upstream.

Problem: acme.sh gives curl each request's headers as arguments, `-H` for each of its `_H1` to `_H5`. A DNS API sets its credential among them: with `dns_cf`, every request to Cloudflare runs as `curl ... -H "Authorization: Bearer <token>"`, which every local user can read in `/proc` for as long as the request runs, although `/etc/config/acme` and acme.sh's own `account.conf` are root's alone.

Why it matters here: the Cloudflare API token that proves the router's name may edit the zone's DNS, and services/certificates requires that it appear in no process's arguments (acme-certificates D5).

What the patch does: before each request acme.sh writes the headers to a temporary file that only its user reads, curl reads them from it (`-H @file`, curl 7.55), and acme.sh removes the file after the request, in `_post` and `_get` alike. Every DNS API is covered, as all set their headers through `_H1` to `_H5`. wget's requests are unchanged: wget takes a header on its command line or from a startup file, and one given to it replaces the user's own; acme.sh uses curl where there is one, which the image has. `PKG_RELEASE` goes to 2. The patch it adds follows acme.sh 3.1.8, which openwrt/packages builds since 2026-12-10 (68508b4).

Verification log: 2026-11-28, on the emulated R4S, the stand-in for Cloudflare's API holding its answer during an issuance: before the patch curl ran as `curl --silent ... -H Content-Type: application/json -H Authorization: Bearer <token> ... https://api.cloudflare.com/client/v4/zones?name=...`. With the patch its line named the header file, `-H @<file>`, and no process's arguments held the token; services/certificates' "No process's arguments" passes. 2026-12-14: refreshed for acme.sh 3.1.8, where the two functions moved: it applies there and is the diff made anew from 3.1.8's file.

### acme-acmesh: a certificate linked whatever stands in the link's place

Patch: `patches/packages/0023-acme-acmesh-replace-whatever-stands-at-a-certificate.patch`, for openwrt/packages.

Problem: the wrapper's hook links an issued certificate, its key and its chains into `/etc/ssl/acme`, each link only if nothing exists at its place. A web server configured for those paths before the first issuance may have filled them: uhttpd's init script generates a self-signed pair where its `cert` and `key` options point when it finds none there and has openssl or px5g. The issued certificate is then never linked, and the server goes on with the self-signed pair for good. A link left dangling does not exist for the test either, and `ln` fails on it.

Why it matters here: a push brings the certificate and the web server's configuration for it together, and the issuance takes a minute: the web server is always configured first (acme-certificates D6).

What the patch does: the hook makes each link with `ln -sf`. The directory is the hook's, and what an issuance puts there is the certificate. `PKG_RELEASE` goes to 3.

Verification log: 2026-11-28, on the emulated R4S, before the patch: uhttpd, reloaded with `cert` and `key` at the links, left a self-signed pair there as regular files; the issuance that followed made the hook's three other links and left those two, and uhttpd served the self-signed pair on. With the patch, in the same order, the links replace the pair, and services/certificates' "Served once issued" passes.

### socat: the TUN address within the interface request

Patch: `patches/packages/0024-socat-keep-the-TUN-address-within-the-interface-requ.patch`, for openwrt/packages; the patch it adds to socat, `net/socat/patches/100-tun-initialize-the-interface-address-as-an-IPv4-address.patch`, is meant for socat upstream.

Problem: socat's TUN address prepares the interface's address in a `struct ifreq` with `socket_init()` for the address family its `pf` option names, through a cast of `ifr_addr` to socat's union of all socket addresses. The member has room for a `struct sockaddr`, with 8 bytes more to the end of the struct on a 64-bit system; with `pf=ip6` the function writes a `struct sockaddr_in6`, 28 bytes, with `pf=unix` a `struct sockaddr_un`, and for a family it does not know the whole union, each past the end of the struct on the stack.

Why it matters here: the ACME wrapper brings socat into the image, and GCC warns of the write (`-Warray-bounds`, `xioopen_tun`): undefined behavior is fixed, not reviewed (quality/undefined-behavior, acme-certificates 3.6).

What the patch does: the address is initialized as the `struct sockaddr_in` that the lines after it set and `SIOCSIFADDR` and `SIOCSIFNETMASK` take, whatever `pf` is. `PKG_RELEASE` goes to 2.

Verification log: 2026-11-28, on the VM: the R4S's build reported the warning in socat 1.8.1.3 before the patch. With it the build reports none in socat, and the image's 49 warnings are the register's.

### cloudflared: the tunnel token in the environment

Patch: `patches/packages/0025-cloudflared-give-the-tunnel-token-in-the-environment.patch`, for openwrt/packages.

Problem: the init script starts a remotely managed tunnel's connector with `--token <token>` on its command line, which every local process can read in `/proc/<pid>/cmdline` for as long as the connector runs, although `/etc/config/cloudflared`, which holds the token, is root's alone.

Why it matters here: the token is all it takes to run a connector of the tunnel, which Cloudflare then sends the tunnel's requests to, and services/cloudflare-tunnel requires that it appear in no process's arguments (cloudflare-tunnel D3).

What the patch does: the init script gives the token to the instance as `TUNNEL_TOKEN` in its environment, which cloudflared reads as it reads the flag and masks in its log. A process's environment is its user's alone to read; procd replaces the instance on a changed environment as on a changed command. `PKG_RELEASE` goes to 2.

Verification log: 2026-11-28, on the emulated R4S, before the patch: the connector ran as `cloudflared tunnel --no-autoupdate ... run --token <token>`. With the script changed by hand as the patch changes it, the command line ended at `run`, `/proc/<pid>/environ` (0400, root's) held the token, and another token with `reload_config` gave another process with the new one. With the patch, on the image: `services/test_cloudflare_tunnel.py`'s "No process's arguments" samples no command line with the token while the connector starts and runs, its "A new token" finds another process with the new token in its environment, and the push's "Secrets on the device" the same after a pushed token.

### cloudflared: no log file by default

Patch: `patches/packages/0026-cloudflared-log-to-the-system-log-alone-by-default.patch`, for openwrt/packages.

Problem: the default configuration names a log file, `/var/log/cloudflared.log`. cloudflared appends to a `logfile` for as long as it runs and never rotates it (only its `log-directory` rotates), and `/var/log` is in memory. The file grows until the router restarts, fastest while the edge is out of reach: each start writes its connectivity checks, a table of some 9 kB, and each failed dial three lines.

Why it matters here: services/cloudflare-tunnel requires that nothing the connector writes grow without bound in the router's memory (cloudflare-tunnel D5). The instance's stderr already goes to the system log, a ring of fixed size, with the same lines.

What the patch does: the default configuration holds the option commented, as it holds the other optional ones; a configuration that names a file still gets one. `PKG_RELEASE` goes to 3.

Verification log: 2026-11-28, on the emulated R4S, before the patch: with the edge not answering, the file held 37 kB ten minutes after the connector's start, 0644; with the edge's names not resolved and procd starting the connector again each half minute, 53 kB after four minutes. With the patch, on the image: the connector's "Starting tunnel" is in the system log, its configuration names no log file, and `/var/log` holds none of its ("Logged to the system log").

### cloudflared: respawned without a limit

Patch: `patches/packages/0027-cloudflared-respawn-the-connector-without-a-limit.patch`, for openwrt/packages.

Problem: cloudflared ends when it cannot resolve the names of Cloudflare's edge, about half a minute after its start, and leaves its restart to the service manager; its own systemd unit restarts it after every failure. The init script asks procd for a respawn with procd's defaults, which give up on an instance that ended six times within an hour of each start: some three and a half minutes into an outage of the resolver or the upstream, procd logs a crash loop, and the connector stays down until the WAN comes up anew or the configuration is reloaded, however long ago the outage ended.

Why it matters here: the tunnel is how the router is reached from outside, by an operator who is not there to restart it (cloudflare-tunnel D6).

What the patch does: the instance is respawned without a limit, five seconds after each end as before (`respawn 3600 5 0`). `PKG_RELEASE` goes to 4.

Verification log: 2026-11-28, on the emulated R4S, before the patch, the edge's addresses held back by the resolver: the connector ended with "Couldn't resolve SRV record" 30 s after each start, procd started it again five times, logged "Instance cloudflared::cloudflared s in a crash loop 6 crashes" three and a half minutes after the first start, and no connector ran from then on. With the patch, on the image: the connector was started more than six times while the names did not resolve, and dialed the edge once they did ("Dialed after its names could not be resolved").

### nlbwmon: the daemon respawned

Patch: `patches/packages/0031-nlbwmon-respawn-the-daemon.patch`, for openwrt/packages.

Problem: the init script asks procd for no respawn. An nlbwmon that ends, killed or crashed, stays down until the service is started by hand or the router restarts; nothing is counted meanwhile, and LuCI's pages show no data, with no word of why.

Why it matters here: services/traffic-accounting requires the accounting back after its daemon ends (lan-services D4).

What the patch does: the instance is respawned, with procd's defaults. `PKG_RELEASE` goes to 3.

Verification log: 2026-11-29, on the emulated R4S, before the patch: `kill -9` of nlbwmon; ten seconds later procd's service list showed the instance not running, exit code 137, and it stayed so until the init script was started by hand. With the patch, on the image: a killed daemon is another process within seconds, holds the counts of before, and counts a download after it ("The daemon killed").

### nlbwmon: stopped while its database can be written

Patch: `patches/packages/0032-nlbwmon-stop-the-daemon-while-its-database-can-be-wr.patch`, for openwrt/packages.

Problem: nlbwmon writes its database to its directory every `commit_interval` and when it is stopped. Its init script has no `STOP`, so nothing stops the daemon at a shutdown: it runs on until procd sends every process SIGTERM, after the shutdown scripts have remounted the filesystems read-only (`umount`, K90). The last write fails, and a reboot loses what was counted since the last commit, a day of it with the package's interval.

Why it matters here: services/traffic-accounting requires a restart of the router to keep what was counted before it (lan-services D3), and the image keeps the database on the writable layer.

What the patch does: the script gets `STOP=40`, ahead of the unmount: the daemon is stopped while its directory can be written. `PKG_RELEASE` goes to 4.

Verification log: 2026-11-29, on the emulated R4S, before the patch, the database in `/etc/nlbwmon`: `/etc/rc.d` held `S60nlbwmon` and no stop link; a device's 8 MiB download was counted, the router rebooted, and afterwards the counts were empty and the period's file the 36 bytes it had been. A procd service with no `STOP` that writes to `/etc` at SIGTERM reported "Read-only file system" on the console at that reboot. With `STOP=40` set by hand and the service enabled again (`K40nlbwmon`): the same download, 8 579 113 bytes received, was there after the reboot to the byte. With the patch, on the image: "After a restart of the router".

### miniupnpd: the daemon respawned

Patch: `patches/packages/0033-miniupnpd-respawn-the-daemon.patch`, for openwrt/packages.

Problem: the init script asks procd for no respawn. A miniupnpd that ends, killed or crashed, stays down until the service is started by hand or the router restarts; its rules stay in the firewall meanwhile, with nobody to expire them or to answer the hosts that would renew them.

Why it matters here: network/port-mapping requires the daemon back after it ends, with the mappings it had given (upnp-pcp D5).

What the patch does: the instance is respawned, with procd's defaults; the daemon reads its mappings back from its lease file. `PKG_RELEASE` goes to 2.

Verification log: 2026-11-29, on the emulated R4S, before the patch: `kill -9` of the daemon; ten seconds later procd's service list showed the instance not running, exit code 137, and it stayed so until the init script was started by hand. With the patch, on the image: a killed daemon is another process within seconds, and the internet still reaches the LAN host at the port mapped before ("The daemon killed").

### miniupnpd: the mappings written again after a firewall reload

Patch: `patches/packages/0034-miniupnpd-restore-the-mappings-after-an-fw4-reload.patch`, for openwrt/packages.

Problem: with fw4, miniupnpd's rules are in chains of fw4's own table, which fw4 makes anew at every reload: the chains come back empty, miniupnpd is told nothing, and it goes on answering for mappings that carry no packet. A reload comes with every interface that goes up, a dial of the WAN above all, and with every service that brings firewall rules.

Why it matters here: the router dials in by PPPoE and its firewall is reloaded three times at each dial; network/port-mapping requires a mapping to carry connections through a firewall reload and at the WAN's new address after a redial (upnp-pcp D4).

What the patch does: the nftables build gets what the iptables build has for fw3, a script the firewall runs after each reload, which a first-boot script of the package registers in the firewall's configuration (`firewall.miniupnpd`). miniupnpd has no signal that writes its rules again, so the service is restarted if it runs: it reads its mappings back from its lease file. fw4 holds its lock while it runs the script, and gives it 30 seconds, and miniupnpd's own start reloads fw4 when the chains are missing: so the script only sends procd an event (`miniupnpd.flushed`), and a trigger of the service restarts it a second later, once for several reloads in a row. A stopped service has no trigger, and stays stopped. `PKG_RELEASE` goes to 4.

Verification log: 2026-11-29, on the emulated R4S, before the patch, five mappings in force: after `fw4 reload` the daemon's chains held no rule, the daemon was the same process with its five leases, and the mapped TCP ports were refused from the internet; after a redial, with its three reloads, the same. A restart of the daemon wrote the five rules again, and the ports carried. With the patch, on the image: the firewall's configuration holds the script's include from the first boot; a mapped port carries again after `fw4 reload`, and after a redial at the WAN's new address, which the gateway then reports ("After a firewall reload", "After a redial"). 2026-12-24, with procd and ubusd built for the host, the init script under busybox and stand-ins for fw4 and the daemon: the script returns at once, a start with the chains missing reloads fw4 once and ends, and a ruleset that fails to load starts no loop.

### ddns-scripts: an updater restarted on its interface's ifup

Patch: `patches/packages/0035-ddns-scripts-restart-an-updater-on-its-interface-s-i.patch`, for openwrt/packages.

Problem: an updater checks its record as it starts and then sleeps for its check interval, ten minutes by default. The package's hotplug script is what makes it check when the address changes: it stops a service's updater on its interface's `ifdown` and starts it on `ifup`. netifd keeps one pending hotplug event for an interface (`interface-event.c`: "An interface can only have one event in the queue and one event waiting for completion"): while the scripts of another interface's event run, an `ifdown` that still waits is overwritten by the `ifup` behind it, and the scripts see the `ifup` alone. `/etc/init.d/ddns start <section>` then names an instance that runs with an unchanged definition, which procd leaves as it is. The updater sleeps on, and the record keeps the address of the session that ended until the next check.

Why it matters here: a redial takes a few seconds from the WAN's going down to its coming up, and the IPv6 interface, an alias on the WAN's device, goes down first: the WAN's `ifdown` waits behind the scripts of that event, the firewall's reload, the accounting's and the port mapper's among them. On a slow or busy router they take longer than the redial. The release verification of 2026-11-30 (build 46311665624) failed on the R4S that way: a minute after a redial the A record held the old address (dynamic-dns-ifup).

What the patch does: on `ifup` the script stops the service's updater, sleeps a second and starts it, the sequence it already had for an `ifupdate` with new addresses, which now takes the same path; the pause is for the updater that ends, whose exit handler removes the section's data files. Where no updater runs, the stop does nothing. `PKG_RELEASE` goes to 9. The cost is a second in netifd's hotplug queue for each service at its interface's `ifup`.

Verification log: 2026-11-30, on the emulated R4S, before the patch. On four loaded cores, as a slow CI runner has them, the WAN came up at 03:10:50 after a redial; 72 s later the A service's log ended at the wait it began before the redial, with no stop and no start, while the AAAA service's log held its stop at 03:10:56 and its start at 03:11:38. Unloaded, with the script run for `ifup` of `wan` alone and the A record on another address (`tests/services/test_dynamic_dns.py`, `test_an_ifup_alone_has_the_record_checked`), the record was not written and the A service's log showed no stop and no start. With the patch, the same day: the services suite and the reviewed-warnings register's tests passed on the R4S (86 passed, 2 skipped), the dynamic DNS module and the register's on the R6S (16 passed, 2 skipped), 49 warnings of the register's kinds in each build, as before. On the four loaded cores the module passed twice (11 passed); in the run whose logs were read from the router, the WAN came up at 05:51:30, the A service's updater was stopped at 05:51:54 and started at 05:52:01, and the record held the new address at 05:52:44, 74 s after the WAN came up.

### miniupnpd: no PCP pinhole to a port below 1024

Patch: `patches/packages/0038-miniupnpd-no-PCP-pinhole-to-a-port-below-1024.patch` (adds the package patch `100-pcpserver-no-pinhole-below-1024.patch`), for miniupnp/miniupnp, carried by openwrt/packages until then.

Problem: a PCP MAP request over IPv6 asks for a pinhole, and miniupnpd opens it to whatever port the request names: its permission rules are for IPv4 alone ("IPv6 permission handling (for the time being, we just assume anyone on IPv6 is a good guy)", at the top of `pcpserver.c`), and `CreatePCPMap_FW()` passes the port to `upnp_add_inboundpinhole()` unchecked. A LAN host, or a program on it, opens SSH, SMB or any other well-known port of its own address to the internet. The same daemon's IGD2 `AddPinhole` refuses an internal port below 1024 (`PinholeVerification()`), as IGD2 recommends for a control point that is not authenticated.

Why it matters here: network/port-mapping keeps a host off the ports below 1024 by the IPv4 rules of `90-orbyt-defaults`; over IPv6 the same host could open them, so what a host may open depended on the address family it asked over.

What the patch does: a pinhole to an internal port below 1024, a wildcard 0 among them, is refused with `NOT_AUTHORIZED`, before an existing one is looked up, as `AddPinhole` refuses it. Ports from 1024 up are opened as before; IPv4 mappings are unchanged. `PKG_RELEASE` goes to 5.

Verification log: 2026-12-09, in the cloud, whose kernel has no IPv6, so no daemon ran there: miniupnpd 2.3.11's source (the release tarball, `PKG_HASH` matched), configured with the package's options, defines `ENABLE_PCP`, `ENABLE_IPV6` and so `ENABLE_UPNPPINHOLE`, and the patched `pcpserver.c` compiles with `-Wall -Wextra` and no warning. On the image: "A low port by PCP", which CI run 48465544116 passed on both boards.

### golang: GOARM64 from the cores TARGET_CFLAGS compiles for

Patch: `patches/packages/0041-golang-take-GOARM64-from-TARGET_CFLAGS-cores.patch`, for openwrt/packages.

Problem: `golang-values.mk` takes `GOARM64` from `CONFIG_CPU_TYPE` alone. rockchip/armv8's is `generic`, for every board from the RK3328 to the RK3588, so Go packages compile for v8.0 also where the configuration's optimization flags give the C the board's cores; a big.LITTLE pair such as `cortex-a76.cortex-a55` would match no core of the lists either.

Why it matters here: the NanoPi R6S's Cortex-A76 and A55 implement v8.2, whose atomics Go then uses without testing for them; tailscale, podman and cloudflared are Go (firmware/toolchain, "Go packages for the board's cores").

What the patch does: the cores are those of the last `-mcpu` of `TARGET_CFLAGS`, which is the CPU type unless the optimization flags name another, without the feature modifiers. Of a big.LITTLE pair the lower level counts; a core the lists do not name, `generic` among them, gives v8.0, as an unknown CPU type did. A build that names no CPU but its CPU type is unchanged.

Verification log: 2026-12-12, the series applies; evaluated with each board's `TARGET_CFLAGS`, `GO_ARM64` is v8.0 (R4S) and v8.2 (R6S); `cortex-x2.cortex-a510` gives v9.0, `cortex-a76.cortex-a53` v8.0, an unknown core beside a known one v8.0. The R4S's dev profile built with it the same day records v8.0, and its tailscaled and cloudflared are byte for byte those of the build without it.

### cloudflared: the connector as a user of its own

Patch: `patches/packages/0042-cloudflared-run-the-connector-as-a-user-of-its-own.patch`, for openwrt/packages.

Problem: the connector runs as root with every capability, as procd starts any service, although it is an outbound client on unprivileged ports that reads its token from its environment and, for a locally managed tunnel, its files under `/etc/cloudflared`. A flaw in it, reached through the edge's connection or an origin's answer, is root's on the router.

Why it matters here: the tunnel is how the router is reached from outside, and the connector the process that talks to the internet for it (services/cloudflare-tunnel, "The connector without privileges").

What the patch does: the package adds a user and group, `cloudflared` (`USERID`, a dynamic id), and the init script runs the instance as them, with no capability and `no_new_privs`, under procd's jail without namespaces. ujail sets up only with a capability set to apply, so the package installs an empty one, `/etc/capabilities/cloudflared.json`. A locally managed tunnel's files are given to the group to read at each start, and a configured log file to the user to write. Where ujail is missing, procd switches the user itself. `PKG_RELEASE` goes to 5.

Verification log: 2026-12-13, the series applies. ujail built from the pinned procd (fb61168), run as root with the empty set, `-U nobody -G nogroup -c` and `-e TUNNEL_TOKEN`, ran its shell with every uid 65534, no capability in any set and `NoNewPrivs` 1; the variable reached the shell, ujail's own command line named it and not its value, and the shell's `/proc/<pid>/environ` was 0400, the user's. Without a capability set, a namespace or a seccomp filter, ujail printed its usage and ended with status 1. On the image: services/cloudflare-tunnel's "The connector's user" reads the connector's status, and "No process's arguments" its environment's owner.

### tailscale: tailscaled with a VPN's capabilities

Patch: `patches/packages/0043-tailscale-run-tailscaled-with-a-VPN-s-capabilities-a.patch`, for openwrt/packages.

Problem: tailscaled runs as root with every capability, although what it does as root is a VPN's: its device, routes, rules and firewall rules, its raw socket and its port.

Why it matters here: tailscaled speaks to the tailnet's peers and its control server for as long as the router runs (services/vpn, "tailscaled with a VPN's capabilities alone").

What the patch does: the package installs `/etc/capabilities/tailscaled.json`, `CAP_NET_ADMIN`, `CAP_NET_RAW` and `CAP_NET_BIND_SERVICE` as the bounding, effective and permitted sets, and the init script gives the instance that set and `no_new_privs` under procd's jail without namespaces. tailscaled stays root, which owns its state and socket. It no longer loads tun itself, which it tries only when its device cannot be made; the package depends on kmod-tun, which the system loads at boot. `PKG_RELEASE` goes to 2.

Verification log: 2026-12-13, the series applies. ujail built from the pinned procd, run as root with the set and `-c`, ran its shell with `CapEff`, `CapPrm` and `CapBnd` 0x3400 (the three capabilities) and `NoNewPrivs` 1, and a shell that one started held the same: root keeps the bounding set across an exec. Read for what it runs by name, without the `PATH` ujail leaves out: `ip` only in its tests, `sysctl` only on FreeBSD, `modprobe` by its path. On the image: services/vpn's "Inspect tailscaled's privileges" reads tailscaled's status once it is logged in with the LAN advertised.

### ksmbd-tools: the user-space server respawned

Patch: `patches/packages/0044-ksmbd-tools-respawn-the-user-space-server.patch`, for openwrt/packages.

Problem: the init script asks procd for no respawn. A `ksmbd.mountd` that ends, killed or crashed, stays down until the service is started by hand, a share's disk comes and goes, or the router restarts. The kernel's server keeps port 445 open meanwhile, but every session it needs the user-space server for, a login above all, fails, and nothing says so.

Why it matters here: the shares on the data disk are services/file-sharing's; firmware/base-system requires every running service started again when it ends.

What the patch does: the instance is respawned, with procd's defaults. `ksmbd.mountd` does not end by design while the service runs. A server started again registers with the kernel's, which takes it in place of the one it lost. `PKG_RELEASE` goes to 7.

Verification log: 2026-12-14, on the R4S image of the 2026-12-11 release in QEMU with a data disk and a share user: `ksmbd.mountd` killed, port 445 still listened and smbclient's login failed (`NT_STATUS_LOGON_FAILURE`); with the init script as the patch has it, procd started a new server within seconds, the kernel logged "Reconnect to a new user space daemon", and the same login listed the share. The test that kills every running instance is the patch's check (general-tests D4).

### crun: 1.31

Patch: `patches/packages/0045-crun-update-to-1.31.patch`, for openwrt/packages.

Problem: openwrt/packages, at its pin of 2026-12-07, builds crun 1.28; the current release is 1.31, released on 2026-11-12. It fixes CVE-2026-115520 (CRIU external mount keys that restore a host path into the container) and CVE-2026-115521 (a rootfs left writable through a redirected read-only remount), and hardens crun against malicious images and containers.

Why it matters here: crun runs the containers of orbyt-containers (services/containers).

What the patch does: `PKG_VERSION` and `PKG_HASH` of crun 1.31, and libocispec at the commit 1.31 names as its submodule. crun now hashes with BLAKE3 and embeds it when no libblake3 is found, as here. `PKG_RELEASE` stays 1.

Verification log: 2026-12-14, the series applies; the package's patch (0058) applies to 1.31 without fuzz or offset. GitHub's tarball of the tag is `git archive` through `gzip -n`, which gives 1.28's and podman 6.1.2's hashes of the feed, so the hash was computed that way. libocispec's mirror hash is that of OpenWrt's download run as a regular user, as CI runs it: as root, tar keeps `git archive`'s group-writable modes and the hash differs.

### podman: 6.2.1

Patch: `patches/packages/0046-podman-update-to-6.2.1.patch`, for openwrt/packages.

Problem: openwrt/packages, at its pin of 2026-12-07, builds podman 6.1.2; the current release is 6.2.1, released on 2026-11-24. 6.2.0 fixes CVE-2026-121885 (image labels that trick auto-update into restarting other units), CVE-2026-111361 (images that bypass digest and signature validation) and CVE-2026-123876 (a bypass of the default seccomp profile's socket rule).

Why it matters here: podman manages the containers of orbyt-containers (services/containers).

What the patch does: `PKG_VERSION` and `PKG_HASH` of podman 6.2.1, which needs Go 1.26; the feed's is 1.27. `PKG_RELEASE` stays 1.

Verification log: 2026-12-14, the series applies; both package patches (0059, 0060) apply to 6.2.1 without fuzz or offset, and the paths the package installs from (the storage's `storage.conf`, the seccomp profile) are where they were.

### db: every sanitizer option through its libtool

Patch: `patches/packages/0047-db-pass-every-sanitizer-option-through-its-libtool.patch` (adds the db patch `libs/db/patches/170-ltmain-pass-every-sanitizer-option-through-to-the-link.patch`; `PKG_RELEASE` goes to 3), for openwrt/packages.

Problem: Berkeley DB links its library with the libtool that `dist/configure` makes from `dist/ltmain.sh`, libtool 2.4's, which drops every sanitizer option from the link, `-fsanitize=*` and `-fsanitize-trap=*` alike. Under LTO the link is where GCC expands the checks, by the options on its line, so the library calls into libubsan, which the musl toolchain does not have. Its build system is in `dist/`, where OpenWrt's autoreconf does not look: the build's libtool does not take its copy's place (patch 0021 of the openwrt series).

Why it matters here: the ci profile builds db, and so the `ubsan` profile since it builds on the ci one; the first run of it stopped there, at patch 0021.

What the patch does: db's `ltmain.sh` passes every option that starts with `-fsanitize` or `-fno-sanitize` through, the change the build's own libtool has (openwrt patch 0019). A build without sanitizers is unchanged.

Verification log: 2026-12-14, db's 16 patches and this one apply with no fuzz to db 5.3.28. Built natively (GCC 13, x86-64) with `-O2 -flto -fsanitize=undefined -fsanitize-trap=undefined`: without the patch the link of `libdb-5.3.so` has none of the options and the library imports `__ubsan_handle_add_overflow`, `_sub_`, `_mul_` and `_negate_overflow`, with 477 trap instructions; with it the link has both options, and the library imports no runtime and has 29,783. Of the packages the `ubsan` build had not reached, the ten whose build system uses libtool (btrfs-progs, coova-chilli, f2fs-tools, iptables, jool, libnetfilter-conntrack, nftables, openvswitch, ppp and xtables-addons) get the build's libtool from patch 0021's autoreconf: run on their sources (autoconf 2.71), it replaced every `ltmain.sh` they carry.

### catatonit: a static PIE

Patch: `patches/packages/0048-catatonit-link-as-a-static-PIE.patch` (adds the package patch `utils/catatonit/patches/100-build-link-as-a-static-PIE-where-the-compiler-can.patch`), for github.com/openSUSE/catatonit, carried by openwrt/packages until then.

Problem: catatonit links with `-all-static`: a static program at a fixed address (`ET_EXEC`), the image's only one once every package is built as a PIE. It has to stay free of a dynamic loader: podman bind-mounts it into containers, as the init of `podman run --init` and as the one program of a pod's infra container (`catatonit -P`), where the container's loader, if it has one, is not musl's.

Why it matters here: podman runs the router's containers (services/containers), and every program of the image is position-independent (firmware/toolchain, "Hardened packages"), whose check failed on catatonit.

What the patch does: catatonit's configure checks whether the compiler links a static PIE (`-static-pie`) and links catatonit so where it can, as a static program otherwise. OpenWrt's GCC links libgcc_s unless `-static` or `-static-libgcc` is given (its patch 850), and `-static-pie` is neither, so the package adds `-static-libgcc` to `TARGET_LDFLAGS`. `PKG_RELEASE` goes to 2.

Verification log: 2026-12-14, in the R4S's ci build: the package patch applies without fuzz, configure finds the static PIE, and the packaged catatonit is `ET_DYN`, static-pie linked, with RELRO and `BIND_NOW`; it runs in qemu-user (`--version`), where a static PIE built the same way loads at another address on each run. Without `-static-libgcc` configure finds none, and catatonit links as before.

### acme-common: ECDSA P-384 keys by default

Patch: `patches/packages/0052-acme-common-make-ECDSA-P-384-keys-by-default.patch`, for openwrt/packages.

Problem: acme.sh 3.1.8 refuses to make a new ec-256 key without `--force`, after Let's Encrypt's advice to default to P-384, and acme-acmesh's hook passes the key type of a certificate's configuration as `--keylength`, `ec256` for a certificate that sets none. Such a certificate, as the package's examples and LuCI's new ones are, is then never issued: its first order fails with "--keylength ec-256 is no longer recommended".

Why it matters here: services/certificates, "Keys on ECDSA P-384": the router's certificate and the ones made in LuCI (package-updates D4).

What the patch does: `ec384` is the default key type, and the deprecation warning's example. A certificate already issued on ec-256 moves to a new ec-384 key at its next renewal, which acme.sh does by itself. acme-common's `PKG_VERSION` goes to 1.5.4.

Verification log: 2026-12-14, the series applies. acme.sh 3.1.8 read for its key lengths: `--issue` with `--keylength ec-256` stops at `_check_keylength` unless `--force` is given, `--renew` replaces an ec-256 key by an ec-384 one, and the account key it makes is ec-384 (`DEFAULT_ACCOUNT_KEY_LENGTH`). The R4S tree builds acme-common 1.5.4, whose init script defaults to `ec384`, and acme.sh 3.1.8 with 0022's patch applied.

### libcap-ng: 0.9.6

Patch: `patches/packages/0053-libcap-ng-update-to-0.9.6.patch`, for openwrt/packages.

Problem: openwrt/packages, at its pin of 2026-12-07, builds libcap-ng 0.8.4, of 2023-12; upstream's release is 0.9.6. Since 0.8.4 the library keeps the existing securebits in `capng_lock()`, uses V3 file capabilities correctly, and changes the supplementary groups in `capng_change_id()` correctly and thread-safely, after a review of every function for correctness (0.9.2).

Why it matters here: miniupnpd drops its capabilities with it (network/port-mapping).

What the patch does: `PKG_VERSION` and `PKG_HASH` of 0.9.6; `PKG_RELEASE` goes to 1. The releases are tags on GitHub, which the source is now: the tag's archive has no configure script, which autoreconf makes as before, and no NEWS, which automake requires, so preparing the source adds it, as the project's `autogen.sh` does. The new cap-audit utility is off by default and stays off.

Verification log: 2026-12-14, the series applies; the archive made from the tag has Buildroot's hash. The R4S tree compiles it, autoreconf'd with the NEWS preparing the source adds, and the library's soname is `libcap-ng.so.0`.

### glib2: 2.90.2

Patch: `patches/packages/0054-glib2-update-to-2.90.2.patch`, for openwrt/packages.

Problem: openwrt/packages, at its pin of 2026-12-07, builds GLib 2.88.1. 2.90 is GLib's current stable series, compatible in API and ABI with 2.88, and 2.90.2 its security release: it fixes a stack buffer overflow in GRegex (#4071), a buffer overflow in `g_unix_socket_address_to_native` (#4110), memory exhaustion by a GDBus client's unterminated authentication (#4100) and a use-after-free in GDBus property calls (!5512). The 2.88 releases after 2.88.1 fixed CVE-2026-15588, a GDBusServer denial of service before authentication, among others.

Why it matters here: conmon, which watches every container podman starts, is built on it (services/containers).

What the patch does: `PKG_VERSION` and `PKG_HASH` of 2.90.2; the C99 patch is refreshed, as meson.build moved by a line. The meson options the package passes are unchanged.

Verification log: 2026-12-14, the series applies; the tarball's hash is Buildroot's, from GNOME's own sums. The C99 patch applies to 2.90.2's meson.build, taken from the tag. GNOME's servers cannot be reached from the cloud this was prepared in, so the R4S tree compiled 2.90.1, the release before, with the patch as refreshed; the library's soname is `libglib-2.0.so.0`. CI builds 2.90.2 itself.

### podman: a PIE where Go packages are

Patch: `patches/packages/0056-podman-build-as-a-PIE-where-Go-packages-are.patch`, for openwrt/packages.

Problem: with `CONFIG_PKG_ASLR_PIE_ALL`, golang-package.mk builds a Go package with `-buildmode pie`, but podman builds its programs through its own Makefile, with `go build` and no build mode. Go then links an ordinary executable through the C compiler, and passes it `-no-pie` only if a test link accepts it; that test runs the first word of `CC` alone, which is ccache in OpenWrt's build, and fails. The hardened specs link podman's code, compiled for a fixed address, as a PIE with text relocations (`DT_TEXTREL`), and musl's loader, which applies relocations without making a segment writable, faults: podman, quadlet and rootlessport die of `SIGSEGV` before their first line runs.

Why it matters here: podman runs the router's containers (services/containers), and every program of the image is position-independent (firmware/toolchain, "Hardened packages"); the R6S's services suite failed on every Pod (run 49253954562), and no file of the image may have its code relocated now ("Read the image's dynamic entries").

What the patch does: the package passes `-buildmode=pie` through podman's `BUILDFLAGS` where golang-package.mk builds PIEs. `PKG_RELEASE` goes to 2.

Verification log: 2026-12-14, in the R4S's ci build: without the patch podman, quadlet and rootlessport are PIEs with `TEXTREL`, and podman dies of `SIGSEGV` in qemu-user right after the loader's last `mprotect`, at the first byte of its read-only Go function table; a small cgo program built with podman's Go environment does the same, and gets `-no-pie` and links at a fixed address once `CC` is the compiler alone. With the patch the three are PIEs without text relocations, their Go tables in RELRO, and run in qemu-user (`podman --version`, `quadlet -version`), podman at another address on each run. No other file of the image has text relocations.

### crun: an update's JSON checked before it is used

Patch: `patches/packages/0058-crun-check-the-generated-JSON-before-using-it.patch` (adds the package patch `100-update-check-the-generated-JSON-before-using-it.patch`), for github.com/containers/crun.

Problem: `libcrun_container_update_from_values`, which `crun update` runs, ignores the status of `json_gen_get_buf`. When json-c cannot allocate the document or its text, the buffer stays unset, and the indeterminate pointer is parsed as the update's JSON. crun's other callers of `json_gen_get_buf` check the status; crun's main has the same code (2026-10-05).

Why it matters here: `podman update` runs `crun update` for the containers of orbyt-containers, and a router runs out of memory more readily than a server. The review of the build's warnings found it (`'buf' may be used uninitialized`).

What the patch does: the update fails with an error, after freeing the generator, as the other callers do.

Verification log: 2026-10-05, found by the review of the R4S's UB-indicative warnings at `-O3` (toolchain-o3 task 3.3) and patched; the patched crun builds in both boards' images since. No test runs json-c out of memory.

### podman: equal database paths matched without resolving them

Patch: `patches/packages/0059-podman-match-equal-database-paths-without-resolving-.patch` (adds the podman patch `utils/podman/patches/020-libpod-match-equal-database-paths-without-resolving-them.patch`), for podman, carried by openwrt/packages until then.

Problem: `ValidateDBConfig` compares the paths the database recorded with the runtime's own, resolving the symlinks of each in turn; a path is resolved only if it exists. Without `--runroot`, the runtime's run root is the database's, the same string. The storage creates the run root after the validation, so a second podman process that creates it between the first one's two resolutions makes the same path compare unequal: `database run root "/run/containers/storage" does not match our run root "/tmp/run/containers/storage": database configuration mismatch`. Since podman 6, only the SQLite state validates its configuration: the BoltDB state is left for the migration to SQLite. Upstream fixed the same race for the volume path by creating it first (containers/podman#23515).

Why it matters here: the image's run root goes through `/run` → `/var/run` → `/tmp/run`, and podman commands start at the same time after a boot or a mount of the data disk: `orbyt-containers serve` and LuCI's Pods page, which lists the Pods with `podman pod ps`. CI run 37324813891 lost a device sync to it (`device-robustness` D4), when the sync still fetched in a container (until honk-router-traffic).

What the patch does: the SQLite state resolves the paths only when they differ as strings; equal paths match. `PKG_RELEASE` goes to 3.

Verification log: the services/containers test "Runtime commands at the same time" runs ten rounds of eight `podman info` at once, each on a scratch storage whose run root does not exist yet. Concurrency alone reproduced nothing in ten rounds without the patch, even with the run root behind 32 symlinks: the window is two path resolutions wide. A symlink on the run root's path that keeps changing its target between two names of one directory (a bind mount), as a concurrent creation changes how the path resolves, made all ten rounds fail without the patch (2026-10-12, R6S).

### podman: the storage's feature probes leave no mounts behind

Patch: `patches/packages/0060-podman-lock-overlay-s-home-mount-for-lazy-feature-pr.patch` (adds the podman patch `utils/podman/patches/021-overlay-lock-home-s-mount-for-the-lazy-feature-probes.patch`, to its vendored copy of go.podman.io/storage), for go.podman.io/storage, carried by openwrt/packages until then.

Problem: the storage's overlay driver probes three kernel features when it is first asked about them, after its initialization: idmapped lower layers, in `Status()`, which `podman info` calls, and in the creation of a layer or a container; volatile mounts, in `Status()` and when it mounts a layer; and data-only lower layers. Each probe mounts in a new directory under the driver's home, then unmounts by path. The store holds its graph lock while the driver initializes, which binds the home onto itself unless it is a mount point already (`mount.MakePrivate`), and while `Cleanup()` unmounts the home at a command's end. It does not hold it for `Status()` or the creations. When another process binds the home while a probe has its mounts under the home's previous mount, the bind hides them. podman warns `Unmount ".../overlay/compat1721885628/lower-mapped": invalid argument`, the probe's directory cannot be removed, and the mounts stay until a reboot.

Why it matters here: the storage is on the data disk, and podman commands run at the same time after a boot or a mount of the data disk (`orbyt-containers serve`, LuCI's Pods page), on a run root in RAM that has no record of the probes yet. Mounts left under the storage keep the data disk's mount busy until a reboot. CI run 38556156281 lost the services/containers test "Runtime commands at the same time" to it in both attempts: its cleanup could not remove the scratch storage (`Resource busy`).

What the patch does: the driver gets a lock of its own, `home.lock` in the `overlay` directory of the run root. It is held while the driver binds the home, while `Cleanup()` unmounts it, and while a probe that runs after the initialization mounts under the home. It keeps two operations on one mount apart, as the graph lock does for the probes of the initialization, and a probe runs once per run root, so once per boot. Taking the graph lock in `Status()` instead would leave the creations' probes unlocked: they run under the layer store's lock, after which the graph lock cannot be taken. The lock file's name stands in a group of its own, the paths within the run home, beside the storage's group of the paths within the home. `PKG_RELEASE` goes to 4.

Verification log: the services/containers test "Runtime commands at the same time" runs ten rounds of eight podman commands at once, three in a row each, with the probes' records removed as they appear, so that every command probes. Without the patch, 7 and 8 of the 10 rounds left the probes' mounts behind in two runs; with it, none of 30 rounds in three runs did, and every command succeeded (2026-10-15, R4S).

### ksmbd-tools: the server reset only for a new configuration

Patch: `patches/packages/0061-ksmbd-tools-reset-the-server-only-for-a-new-configur.patch`, for openwrt/packages.

Problem: every reload of the service reset the kernel's server, whatever had changed. A commit of the system or dhcp configuration, a new address of the LAN's interface or its link going down and up each ended every session, with the copies under way. The init script also killed `ksmbd.mountd` itself, which procd counts as a crash: the server was away for the 5 seconds of a respawn, and after six reloads for good. While no interface was up, the server was given an empty list of them, which it takes for every device.

Why it matters here: the configuration push commits the system configuration while the LAN copies files, the router has a single LAN port on the R4S, whose link follows the switch behind it, and services/file-sharing offers the shares to the LAN alone.

What the patch does: the kernel's server takes `[global]` only from the first `ksmbd.mountd` after a reset, so a new configuration needs the reset, and nothing else does. The init script keeps a copy of the configuration served and resets the server when the new one differs; procd restarts `ksmbd.mountd`, whose file changed, and stops it when the service stops. The devices of the interfaces are named whether they are up or not, since the server listens on a device of its list while that is up; without any device it is not started. The reload on an interface's events stays: it finds the configuration as it was, and starts orbyt-discovery's instance (patch 0057) anew for a new address or device. `dhcp`, which holds nothing the server uses, reloads it no more. `PKG_RELEASE` goes to 9.

Verification log: 2026-12-24, with procd and ubusd built for the host, the init script under busybox and stand-ins for the module and `ksmbd.mountd`: before the patch a commit of `system` or `dhcp`, an interface's event and each reload reset the server, and every second of eight reloads left `ksmbd.mountd` down, `respawn_count` rising to 4; with it the same process went on through all of them, and a change of a share's options reset the server once and restarted `ksmbd.mountd`, `respawn_count` 0. The test of a session that goes on through a reload is "A copy through a change of the router's configuration" (services/file-sharing).

### miniupnpd: only the lease of the port itself removed

Patch: `patches/packages/0062-miniupnpd-remove-only-the-lease-of-the-port-itself.patch` (adds the package patch `101-remove-only-the-lease-of-the-port-itself.patch`), for miniupnp/miniupnp. Its master has the IPv4 half, a part of 671e5c0a81d8.

Problem: `lease_file_remove()` drops every line of the lease file that starts with the protocol and the port, with nothing after the port. A client that renews TCP 4000 so takes TCP 40000 to 40009 out of the file. `lease_file6_remove()` does the same, and cuts what it compares at 31 characters, within most IPv6 addresses, so that it takes out the pinholes of every port of a host and of its neighbors.

Why it matters here: the lease file is what the daemon writes its mappings again from after a reload of the firewall (patch 0034), and what the web interface reads and deletes them by (luci 0006).

What the patch does: it compares up to the separator after the port, with room for the longest address. `PKG_RELEASE` goes to 6.

Verification log: 2026-12-24, both functions built for the host and run on a file of three leases each: TCP 4000 removed took TCP 40001 with it, and one pinhole all three; with the patch only the lease named goes.

### acme-acmesh: the state of the last failed issuance alone kept

Patch: `patches/packages/0063-acme-acmesh-keep-the-state-of-the-last-failed-issuan.patch`, for openwrt/packages.

Problem: the hook moves the state of an issuance that failed aside, to `<domain>.failed-<time>`, so that the next one starts afresh. Nothing removes these directories.

Why it matters here: cron asks for the certificate every night. One that cannot be issued, as while the name is not delegated yet or once the token has expired, left a directory a night in `/etc/acme`, on the boot disk, and every upgrade took them along.

What the patch does: the earlier ones go before another is made, so what the last failure left is there to be looked at. `PKG_RELEASE` goes to 4.

Verification log: 2026-12-24, the hook run three times under busybox with a client that fails: three directories without the patch, the last one with it.

## The luci series

### luci-base: the host tools built in the host build directory

Patch: `patches/luci/0001-luci-base-build-po2lmo-and-jsmin-in-the-host-build-d.patch`, for openwrt/luci.

Problem: luci-base's host build compiles `po2lmo` and `jsmin` with `make -C src/`, in the package's own source directory, after it has written its prepared stamp. Their objects and binaries are then newer than that stamp, so every build prepares luci-base again, for the host and for the target, and packages it anew.

Why it matters here: with the rest of build-acceleration, luci-base was the only package a build with nothing changed still prepared and compiled.

What the patch does: `Host/Prepare` already copies `src/` into the host build directory, so `Host/Compile` builds there, and `Host/Install` takes the tools from there.

Verification log: 2026-10-04, both tools build from a copy of `src/`, as in the host build directory, and with the patch a build with nothing changed no longer prepares luci-base.

### luci-base: the string hash without shifting a negative value

Patch: `patches/luci/0002-luci-base-hash-without-shifting-a-negative-value.patch`, for openwrt/luci.

Problem: `sfh_hash()`, which keys LuCI's translation catalogs, shifts the third of the trailing bytes, as a `signed char`, left by 18 bits. For a byte of 0x80 or more, as UTF-8 text has, that shifts a negative value, which is undefined behavior.

Why it matters here: the `ubsan` profile's third run trapped here translating a page into Simplified Chinese, and the page did not render.

What the patch does: the value is shifted as `uint32_t`. That keeps every hash as GCC computed it, so the catalogs that `po2lmo` made still match.

Verification log: no later run of the `ubsan` profile trapped here (`docs/undefined-behavior.md`).

### luci-app-cloudflared: the log page from the system log

Patch: `patches/luci/0003-luci-app-cloudflared-show-the-system-log-s-lines.patch`, for openwrt/luci.

Problem: the log page reads `/var/log/cloudflared.log` whole through rpcd's file read at each poll and parses each line as JSON. rpcd reads no file beyond 256 KiB, and cloudflared never rotates the file: once it has grown past that, the page shows only its error, and with no `logfile` configured it never shows anything.

Why it matters here: the image's connector writes no log file (packages patch 0026), and services/cloudflare-tunnel requires the connector's log in the web interface (cloudflare-tunnel D5).

What the patch does: the page is LuCI's own view of a service's lines in the system log (`tools.views.LogreadBox`), as luci-app-acme's log page is, with that view's filters in place of the page's own; the ACL reads the log in place of the file.

Verification log: 2026-11-28, on the emulated R4S: `ubus call file read` of a 200 kB file gave its content, of a 300 kB file "Operation not supported". With the patch, in a browser on the emulated R4S, the Log tab showed the connector's 66 lines of the system log, each of its tag, with LuCI's filters above them.

### luci-app-upnp: the mappings in force listed and deleted

Patch: `patches/luci/0006-luci-app-upnp-list-and-delete-the-mappings-in-force.patch`, for openwrt/luci. Upstream has the same fix under review as openwrt/luci#9269 and #9200, not this project's; the patch goes when one lands.

Problem: the page's backend reads the active mappings from miniupnpd's nftables chain, a line of `nft list` at a time, and expects `dnat` right after the port. miniupnpd 2.3 writes its rules with a counter between the two (`th dport 40000 counter packets 0 bytes 0 dnat ip to ...`): no line matches, and the page lists no mapping, however many are in force. The page then names a mapping to delete by its place in the list, and the backend removes the line at that place from the lease file. A renewal leaves the rule where it is and moves the lease to the file's end, so that deleting one mapping takes another away.

Why it matters here: network/port-mapping requires the mappings in force in the web interface (upnp-pcp D8), and the list is where an administrator sees what the LAN's hosts opened, and removes it.

What the patch does: the backend reads a rule with or without its counter. It names each mapping by its protocol and external port, which are one mapping's alone and start its lease's line, and the page and the status overview delete it by that name.

Verification log: 2026-11-29, on the emulated R4S, before the patch: with a mapping of TCP port 40008 in force, its rule in `upnp_prerouting` with a counter, `ubus call luci.upnp get_status` listed no rule for it (the module's page test failed on that). The patched pattern, run under ucode on a rule with a counter and on one without, reads the protocol, both ports and the address of each. With the patch, on the image: `get_status` lists the mapping with its ports and the host's address ("The page and its mappings"). 2026-12-24, the backend under ucode with a stand-in for `nft`, a renewed mapping's lease at the end of the file: it deletes the lease of the mapping named and no other, and refuses a name that is none.

### rpcd-mod-rrdns: the room the name has left

Patch: `patches/luci/0009-rpcd-mod-rrdns-give-snprintf-the-room-the-name-has-l.patch`, for openwrt/luci.

Problem: `rrdns_next_query()` writes an IPv6 address's 64 nibble labels into `dname[73]`, then `ip6.arpa` behind them with `snprintf()`, and gives it `p - dname - 1` as its size: 63, where 9 bytes are left. The string fits, but the size names memory past the array, and a fortified `snprintf()` that knows the room left traps.

Why it matters here: every package is built at `_FORTIFY_SOURCE=3` (firmware/toolchain, "Hardened packages"), whose `snprintf()` reads the room left in `dname` through `__builtin_dynamic_object_size`. rpcd died on the first reverse lookup of an IPv6 address, which `luci-rpc`'s `getHostHints` asks for a LAN host with a global address, and the port mapping page's backend, waiting on it, timed out on both boards (network/port-mapping, "The page and its mappings", run 49253954562).

What the patch does: `snprintf()` gets the room left in `dname`. The package gets a `PKG_RELEASE` of 2.

Verification log: 2026-12-14, on the R4S's ci image in QEMU: `ubus call network.rrdns lookup` with an IPv4 address answers, and with an IPv6 one times out while procd starts a new rpcd. With the patched module, rpcd answers a lookup of two IPv6 addresses and an IPv4 one and keeps running.

### luci-mod-status: a record's time, read without its alignment

Patch: `patches/luci/0010-luci-mod-status-read-a-record-s-time-without-alignme.patch`, for openwrt/luci.

Problem: `luci-bwc`, which keeps the history behind LuCI's realtime graphs, reads the time that begins every record through a pointer to a traffic record, whose 64-bit counters ask for 8 bytes of alignment. A load record has 12 bytes, so the last of a file's 60 lies on 4, and the access is undefined behavior.

Why it matters here: the `ubsan` profile's weekly run trapped here on both boards, on the test that opens every page of the menu (run 50538009178), at every load record, so the graph of the load stays empty.

What the patch does: the time is copied out of the record with `memcpy()`, whatever the record's type. The package gets a `PKG_RELEASE` of 6.

Verification log: 2026-12-21, `update_file()` built natively with `-fsanitize=undefined` and run once for each of the four record sizes: a misaligned access is reported for the 12-byte record alone without the patch, and none with it, and the files come out the same.

### luci-mod-status: the overview's sections by name

Patch: `patches/luci/0011-luci-mod-status-name-the-overview-s-sections.patch`, for openwrt/luci.

Problem: Status → Overview draws every section alike, and nothing in its markup says which is which. A theme that lays them out can only guess by what a section holds, and a section the reader has collapsed holds nothing. The view meant to know their names, for a section without a title of its own, but took them from the class name, which LuCI's loader numbers (`[Anonymous46Class]`), so the pattern never matched.

Why it matters here: the theme draws the overview in rows of cards of one height (web-redesign D3), the memory beside the storage and the ports beside the shaping, and gives each kind of section its own columns.

What the patch does: the view keeps the name of each include's file without the number that orders it (`memory` of `20_memory.js`), puts it on the section's element as `data-include`, and titles a section without a title after it. The package gets a `PKG_RELEASE` of 7.

Verification log: 2026-12-24, in a browser against an image in QEMU, with the patched view: all eleven sections carry their names (before, their class was `[Anonymous46Class]` and the numbers after it), collapsed ones too, and they keep their titles and their order.

### luci-mod-status: each filesystem once

Patch: `patches/luci/0012-luci-mod-status-list-each-filesystem-once.patch`, for openwrt/luci.

Problem: the overview's storage section lists every mount but `/`, `/dev`, `/overlay`, `/rom` and `/tmp`. Podman mounts shared memory, a network namespace and an overlay for each container, and procd's jails a tmpfs, so the section fills with meters of no use, named by paths of a hundred characters, and shows the disk that holds the containers once for each of its mounts.

Why it matters here: every image runs containers from the data disk, and has its overlay's filesystem at `/rom/overlay` as well, whose room is the "Disk space" above it.

What the patch does: `getMountPoints` returns each filesystem's type, and the section leaves out those in memory (tmpfs, ramfs), those stacked on another (overlay), every mount of a device after its first, and `/rom/overlay`. System → Mount Points, which reads the same call, still lists every mount. luci-mod-status gets a `PKG_RELEASE` of 8; luci-base has none of its own.

Verification log: 2026-12-24, in a browser against an image in QEMU, with the patched call and view and the mounts of a router with three containers on a btrfs disk: the section shows the disk space, the temporary space and the disk, where it showed eleven meters. The call answers with every mount and its type.

### luci-app-qosify: a device's facts as pairs

Patch: `patches/luci/0013-luci-app-qosify-list-a-device-s-facts-as-pairs.patch`, for openwrt/luci.

Problem: what qosify shapes is shown as a badge and a sentence, "device: %s, ingress: %s, egress: %s", on the status overview and on the app's own page. In a narrow cell the sentence breaks wherever the line ends: between a name and its value, and in Chinese within a word. The codepoints of a class are such a sentence too.

Why it matters here: the overview's card for the shaping is half a row wide (web-redesign D3), and on it the Chinese page broke 入站, "ingress", in two.

What the patch does: the badge and the three facts, and a class's two, are items of `ui.itemlist()`, LuCI's list of names and values, which its interfaces' pages use. A theme can keep each whole; this image's does (web-redesign D7). The names are strings of luci-base, which has them in Chinese.

Verification log: 2026-12-24, in a browser against an image in QEMU, with the patched views, in English and Chinese, at 375, 800, 1024 and 1280 pixels: every name is on its value's line, on the overview and on the app's page.

### luci-mod-status: each version whole

Patch: `patches/luci/0014-luci-mod-status-keep-each-version-whole.patch`, for openwrt/luci.

Problem: the overview's "Firmware Version" is the firmware's version and LuCI's in one string, and a line too short for both breaks within either.

Why it matters here: the overview shows the system's facts in three columns (web-redesign D3), and both versions together are longer than one.

What the patch does: the two are items of `ui.itemlist()`, without names and with the slash between them. The package gets a `PKG_RELEASE` of 9.

Verification log: 2026-12-24, in a browser against an image in QEMU, with the patched view, at 375, 800, 1024 and 1280 pixels: the line breaks after the slash, or not at all.

## QEMU's

### sdhci-pci loses its card on loadvm (QEMU)

Patch: `patches/qemu/0001-hw-sd-sdhci-pci-migrate-the-PCI-device-state.patch`, for qemu/qemu.

Problem: `sdhci-pci` takes the migration description of the sysbus SDHCI variants, `sdhci_vmstate`, which holds only the controller registers. Its PCI configuration space is never saved, so after `loadvm` (or a migration) the BAR is unmapped, every register reads as all ones, and the guest loses its card ("Controller never released inhibit bit(s)").

Why it matters here: since r4s-ab-rollback, the emulator boots the factory image from its boot disk, an SD card or an eMMC on `sdhci-pci`, and the tests return the machine to a `savevm` snapshot between every two tests.

What the patch does: it gives `sdhci-pci` a description of its own: the PCI device state first, then the shared controller state. Its migration section is then named `sdhci-pci` rather than `sdhci`, so a stream from an earlier QEMU no longer loads into `sdhci-pci`; such a stream holds no PCI state, and its guest lost the card anyway. `nix/qemu.nix` builds the emulator's QEMU (aarch64 guests only) with it, and with every other patch in `patches/qemu/`.

Verification log: 2026-09-29, QEMU 11.1.1 builds with the patch, and the emulation tests, which restore a snapshot between every two tests, pass with the SD card. 2026-10-26, QEMU 11.1.2 builds with it; its `sdhci-pci.c` still migrates no PCI state.

## Pebble's

### Pebble: no authorization reused at a reuse percentage of 0

Patch: `patches/pebble/0001-wfe-reuse-no-authorization-at-PEBBLE_AUTHZREUSE-0.patch`, for letsencrypt/pebble. Upstream has the same fix under review as letsencrypt/pebble#585 (issue #584), not this project's; the patch goes when it lands.

Problem: when an order names an identifier for which the account holds a valid authorization, Pebble makes a new one only if `rand.Intn(100)` is greater than the reuse percentage (`PEBBLE_AUTHZREUSE`). `rand.Intn(100)` is 0 in one order of 100, so at 0 Pebble still reuses the valid authorization in 1 % of orders (and at 50 in 51 %): such an order is ready without a challenge.

Why it matters here: the network sandbox runs Pebble with `PEBBLE_AUTHZREUSE=0`, so that every issuance is validated anew (`tests/orbyt_tests/sandbox/net.py`), and the certificate tests and the configuration push's secrets test wait for the DNS-01 challenge's record at the Cloudflare stand-in, with the ACME account kept between issuances. On 2026-12-01 two R6S runs each lost one test to an order that went without its challenge: run 46564410126 (`test_the_token_is_in_no_process_s_arguments`) and run 46600686051 (`test_secrets_on_the_device_are_root_s`); in both, Pebble's log shows the order finalized with no challenge answered.

What the patch does: it compares with `>=`, so a new authorization is made in all but `PEBBLE_AUTHZREUSE` of 100 orders: none is reused at 0, and every one at 100, as before. `nix/pebble.nix` builds the tests' Pebble with it, and with every other patch in `patches/pebble/`.

Verification log: 2026-12-01, Pebble 2.6.0 (nixos-26.05) builds with the patch, its own tests passing. With lego issuing one name 500 times on one account against Pebble (`PEBBLE_VA_ALWAYS_VALID=1`, `PEBBLE_AUTHZREUSE=0`), the stock Pebble reused an authorization 6 times and the patched one never; at 100 the patched one reused it for every order after the first (19 of 20), and at 50 for 48 of 100. Pebble's main branch still compares with `>`. 2026-12-12, Pebble 2.10.1 (nixos-26.11): the patch applies 20 lines lower and Pebble's own tests pass; its main branch (e06fce8, 2026-12-02) still compares with `>`.

## The feed packages' own

### einat marks the inbound packets it translates back

Patch: `feed/net/einat/patches/100-mark-inbound-packets-translated-back.patch`, for EHfive/einat-ebpf.

Problem: einat reverse-translates inbound packets in its tc ingress program, before netfilter sees them, and leaves no trace of having done so. A firewall behind it cannot tell a packet einat let in (a reply, or a new flow to a mapped port under full-cone filtering) from one that arrived for an internal address by other means (a spoofed destination). The usual answer, accepting every forwarded packet from the external zone towards the internal ones, accepts both.

Why it matters here: einat runs with `--inbound-mark 0x20000000` (the bit `config/marks.tsv` gives it), and its init script adds one fw4 rule that accepts forwarded packets from wan to lan carrying the bit (r4s-ebpf-datapath D2, D3).

What the patch does: an `inbound_mark` option (`--inbound-mark` on the command line), ORed into `skb->mark` by `ingress_rev_snat` after a successful reverse translation. It is a read-only global of the BPF object, 0 by default, which marks nothing, so without the option einat behaves as before. Hairpinned packets never pass `ingress_rev_snat` (egress redirects them), so they stay unmarked. The Rust side adds the option to the configuration and the command line (hexadecimal accepted) and passes it with the other globals; the rodata struct gains explicit padding, as the loader requires a layout without implicit padding.

Verification log: 2026-09-29, the patch applies to einat-ebpf 0.1.11 (`ba647ce`) and builds with the aya loader. 2026-11-15, einat 0.2.0 (aya 0.16): the patch's range-diff against its 0.1.11 form is empty, its index lines and one hunk's offset the only change; it builds, and the NAT tests pass on the emulated R4S, the inbound connection the mark lets in among them.

### einat: the end when its interface cannot be configured

Patch: `feed/net/einat/patches/200-end-when-an-interface-cannot-be-configured.patch`, for EHfive/einat-ebpf.

Problem: when einat cannot load, attach or configure its eBPF programs, at its start or when the interface comes back, it logs the error and runs on, translating nothing until the next link change. Its supervisor sees a running service.

Why it matters here: the firewall leaves the WAN's traffic to einat while einat runs (`/usr/libexec/einat-start`), and masquerades it once einat has ended (network/nat, "Fall back to masquerade when einat stops"). An einat that runs without translating lets the LAN out with its own addresses.

What the patch does: such an error ends the process with the error's status, so that procd starts it again. An interface that went away, went down or was replaced while einat configured it is no such error: the link event that says so is still to come, and einat waits for it as before.

Verification log: 2026-12-24, einat 0.2.0 with the aya loader on a pair of veth devices in a network namespace: without the capabilities to load a program it ended with status 1, at the start and at a link change; it ran on through devices removed, set down and made anew while it attached.

### honk: its eBPF objects, built with OpenWrt's Rust

Patch: `feed/net/honk/patches/001-build-ebpf-build-the-objects-with-a-distribution-s-Rust.patch`, for daeuniverse/honk.

Problem: honk builds its eBPF objects with a script of its own (`ci/ebpf-objects.sh`), and honk-core's build embeds only objects whose receipts name the compiler that `crates/honk-ebpf/rust-toolchain.toml` pins. The script calls that compiler as `cargo +<nightly>`, which only rustup provides.

Why it matters here: the firmware builds honk with OpenWrt's own Rust (honk-datapath D2), with no rustup and no nightly.

What the patch does: `HONK_EBPF_TOOLCHAIN` names the distribution's Rust. The script then uses the `cargo` and `rustc` in `PATH`, takes the crate's lockfile as it is and writes that name into the receipts, and honk-core's build, given the same name, checks them against it. Without the variable, nothing changes. The recipe sets it to the tree's Rust version and `RUSTC_BOOTSTRAP=1`, which admits `-Zbuild-std` alone: the programs use no unstable feature.

Verification log: 2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1, bpf-linker 0.11.0 on rustc's LLVM 23): the script builds and verifies the three objects, `honk-host` at 28,560 bytes under the 32,768 it may have, and honk-core's build embeds them.

### honk: built with Rust 1.99

Patch: `feed/net/honk/patches/002-build-outbound-build-with-Rust-1.99.patch`, for daeuniverse/honk. It goes once OpenWrt ships Rust 1.100.

Problem: one struct of honk-outbound derives `Default` over a `std::sync::Once`, which implements it only since Rust 1.100. Nothing else in honk needs that release.

Why it matters here: the tree's Rust is OpenWrt's, 1.99.1.

What the patch does: the socket is tuned through a `OnceLock<()>`, which has always had `Default` and runs its closure once as `Once` does.

Verification log: 2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1): without the patch honk-outbound fails to compile there (`the trait bound std::sync::Once: std::default::Default is not satisfied`), its only error; with it honk-core and its tests compile.

### honk: check, offline admission of a configuration

Patch: `feed/net/honk/patches/003-feat-cli-add-check-offline-admission-of-a-configuration.patch`, for daeuniverse/honk.

Problem: honk-core cannot say whether it would take a configuration without starting, which binds its listeners and attaches its programs. A reload is no answer: SIGHUP keeps the old configuration on refusal and says so only in the log.

Why it matters here: the firmware wraps the operator's configuration in an entry of its own (honk-datapath D4), and config-push must refuse a configuration honk would refuse before the router changes (ops/config-push), as the init script must before it starts or reloads honk (D5).

What the patch does: `honk-core check` admits the `-c` entry offline as a start would: the entry and its includes parsed, validated and assembled, with the configuration as its own active one, then routing and DNS compiled over the geodata it finds, its data directory's first. It shares the native API's offline admission, which refuses a candidate whose geodata file is missing; a start and a reload run without it instead (its rules match nothing until the file is fetched), so the patch splits that admission's compile from the refusal (`CapturedConfig::compile_for` under `validate_for`), lets geodata load from a given data directory (`GeoSourceSet::load_from`, which `load` calls with the process-wide one), and admits for a start through `offline::validate_for_start`, which reports a missing file as a `geo-asset-missing` warning. Nothing is bound, attached, created or written. Each finding goes to standard error as `<file>[:line[:column]]: <severity>[<code>]: <setting>: <message>`, without values, which may be secrets and with the entry's name where the finding names no file, and the command exits nonzero when a start would refuse the configuration. It needs the `native-api` feature, as that admission does, and a `.dae` entry, and is refused with `--store db`. Unit tests beside it: a configuration a start takes, admitted without creating its data directory; one whose geodata is not there yet, admitted with the warning; a routing target no group declares, a syntax error and an include outside the entry's directory, refused. The tests load geodata from their own data directory alone (`GeoSourceSet::load_pinned`): honk also looks in fallback directories, `/etc/dae` among them, where upstream's weekly CI installs `geosite.dat`. The CLI reference, in English and both Chinese pages, has the command.

Verification log: 2026-11-13, on the emulated R4S: the init script checks the entry before every start and reload, and the ops suite's config-push tests pass, among them the refusal of a routing target no group declares and of a syntax error, with the router's configuration unchanged; the storage tests of honk's state find it starting on a router whose geodata is not there yet.

2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1), honk-core's unit tests with every patch of this section: 3,313 pass, `check::`'s five, `routing::geo::`'s and `native_api::offline`'s among them. The others that fail there need what the container lacks: IPv6 (19), upstream's `geosite.dat` (4) and `/proc/<pid>/wchan` (1).

### honk: the namespace registry, shared

Patch: `feed/net/honk/patches/004-fix-daens-keep-the-namespace-registry-as-other-tools-share-it.patch`, for daeuniverse/honk.

Problem: honk binds its `daens` namespace into `/run/netns`, the registry of named network namespaces that `ip netns` keeps and podman shares for its containers' namespaces. Where the registry is no mountpoint, honk mounts a tmpfs over it, which hides the namespaces registered before it, and unmounts that tmpfs on stop, taking along every namespace registered there while it ran.

Why it matters here: honk runs beside the containers on the data disk (honk-datapath D5). On the emulator, honk started after the app Pod stacked a tmpfs on podman's registry (`/proc/self/mountinfo`: podman's `/tmp/run/netns` with the Pod's two nsfs mounts, honk's tmpfs on it), `ls /run/netns` showed `daens` alone, and `podman pod restart` warned `container netns not found: open /run/netns/netns-…: No such file or directory`. Started the other way round, as the data disk's late mount does (honk at boot, then the Pods and honk's restart onto the disk at once), the Pods' namespaces went with honk's tmpfs and the Pod failed to start (`netavark: invalid namespace path`).

What the patch does: the registry is made a mountpoint as iproute2 and podman make it: shared, and where that fails with `EINVAL` because it is none, bound onto itself first, recursively, so that every namespace registered there stays in view. Nothing undoes it. A root-only unit test in a private mount and network namespace registers a namespace before the setup, while the registry is no mountpoint, and one during it, and checks that both still name a namespace after the cleanup.

Verification log: 2026-11-13, as root on the VM (aarch64 Linux): the registry test fails without the patch (`ENOENT`: the namespace registered before the setup was hidden by the tmpfs) and passes with it. On the emulated R4S: without the patch, honk started beside the app Pod covered podman's registry with its tmpfs, and the storage test of the data disk's late mount failed (`netavark: invalid namespace path`); with it the services suite passes, among it the containers test of honk's restart beside the Pods (a namespace registered before honk started and one registered while it ran) and the late mount.

### honk: a verdict for a packet no longer queued

Patch: `feed/net/honk/patches/005-fix-nfqueue-a-verdict-for-a-packet-no-longer-queued-ends-nothing.patch`, for daeuniverse/honk.

Problem: honk sends its NFQUEUE verdicts on the queue's socket, where its listener reads, without asking for acknowledgements, and the kernel answers a verdict there only when it fails. The listener took every message but a queued packet for a protocol failure, so the kernel's answer to a verdict whose packet it had already dropped ended the listener and honk with it: `NFQUEUE listener failed: unexpected netfilter netlink message type 2` (honk #476). The kernel drops queued packets on its own: every packet of every queue whenever any netfilter hook of the namespace is unregistered (`nfqnl_nf_hook_drop` flushes them all, Linux 6.18), as a firewall replacing its table does, and those of a device that goes down; a verdict that comes after finds no packet (`ENOENT`).

Why it matters here: fw4 reloads its table on every firewall change and interface event, and honk queues the first packet of every new direct UDP flow whose route a domain rule could still change, as with any configuration that routes by domain. On the emulator, with 200 new UDP flows a second to a direct target and a domain rule, fifteen `fw4 reload`s ended honk four times; procd respawned it until its respawn limit, then left it down. A reload of honk itself (SIGHUP) did not end it there.

What the patch does: the listener reads an answer to a verdict as what it is. `ENOENT` says the packet is gone and nothing is left to decide; any other refusal of a verdict, or an answer to anything else, stays fatal and now names the error (`VerdictRefused`). The verdict message type gets its name, `NFQNL_MSG_VERDICT`, where verdicts are built. A unit test dispatches the kernel's answers (an `ENOENT` for a verdict, then a queued packet; `EPERM`, an acknowledgement and an answer to a configuration message); a root-only kernel test in a network namespace of its own holds a queued packet's verdict, brings the loopback device down, sends the verdict and checks that the listener goes on serving. Both fail without the change.

Verification log: 2026-11-13, on the VM (aarch64 Linux): the new unit test fails without the change (the answer ends the dispatch), and, as root, the new kernel test on the unpatched listener with `UnexpectedMessage { message_type: 2 }`; with it both pass. On the emulated R4S, with 200 new UDP flows a second waiting for honk's decision (a domain rule): unpatched, fifteen `fw4 reload`s ended honk four times (`NFQUEUE listener failed: unexpected netfilter netlink message type 2`) and procd's respawn limit then left it down through fifteen honk reloads; patched, the same honk process ran through fifteen `fw4 reload`s and fifteen honk reloads, its queue bound after each, and the network suite passes, 58 tests, among them the transparent-proxy test of firewall reloads while flows wait for honk.

2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1), honk-nfqueue's unit tests: 31 pass; the two kernel tests need root and were not run.

### honk: token cleanups past the bound, left to the janitor

Patch: `feed/net/honk/patches/006-fix-nfqueue-leave-token-cleanups-past-the-bound-to-the-janitor.patch`, for daeuniverse/honk.

Problem: a packet honk sheds before its flow reaches the correlator (its ingest queue full, the backend not readable within the hold) schedules a token cleanup, which retires the flow's kernel staging. The scheduled cleanups are bounded by the queue's length (4096), and reaching the bound is fatal (`scheduled cleanup set reached NFQUEUE maxlen`), as if a cleanup could not outnumber the queue's packets. It can: a cleanup outlives the packet it came from, which is shed at once while its token cleanup waits for the drain. When flows are shed faster than their staging can be retired, the set fills however fast the drain is, and honk exits.

Why it matters here: with any domain rule, every new direct UDP flow waits for honk's decision, and an overloaded router sheds some of them. On the emulator under CI-like load, the set held up to 2,865 of its 4,096 while a stream of 200 new flows a second was shed for ninety seconds. That margin is one CI's slower runners need not leave. honk's other bounds shed and count on overload: a full ingest queue (`actorQueueFull`), a full correlator (`correlatorFull`), and the kernel's full queue (`kernelDropped`), whose packets' staging the janitor reclaims once it expires.

What the patch does: a token cleanup the full set has no room for is left to the staging's expiry and the janitor, and counted (`cleanupFull` among the API's NFQUEUE metrics), instead of ending the process. A token cleanup only hastens the retirement of staging the kernel keeps fenced by its token: without it, the staging expires 120 s after the flow's first packet, and the flow's packets are queued and dropped until then, as for the staging of a packet the kernel's queue dropped and userspace never saw. That costs the flows shed past the bound up to two minutes; ending the process takes every flow down instead, and procd's respawn limit may keep honk down. A flow cleanup always has room: it settles one of the correlator's cells, so flow cleanups never outnumber them. honk's design document and API reference, in English and both Chinese pages, describe it. Tests: a full set leaves one more token cleanup to the janitor, counted and without a fatal, and still takes a flow cleanup; the API's metrics test reads the counter.

Verification log: 2026-11-15, on the VM (aarch64 Linux): the test of a full set fails with the fatal bound. On the emulated R4S under CI-like load, the same honk process ran through the test of a stream of new flows in three runs, the set holding up to 1,461, 2,365 and 2,290 of its 4,096: the emulator did not fill it, and the patch is for a runner slower than it.

2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1), honk-core's NFQUEUE tests: 68 pass, 2 need root and were not run.

### honk: a WAN egress pass continues the tcx chain

Patch: `feed/net/honk/patches/007-fix-ebpf-a-WAN-egress-pass-continues-the-tcx-chain.patch`, for daeuniverse/honk.

Problem: honk's `wan_egress` program runs after the route lookup, on what the router itself sends out of the WAN. Its direct verdict, and its guard for honk's own sockets and for classified packets, returned `TC_ACT_OK`, which ends the tcx chain: a program attached after honk's on the same hook never saw those packets, nor did any legacy `clsact` filter. Its other passes (forwarded, multicast, VLAN-tagged, unparsed) already returned `NEXT`.

Why it matters here: honk binds the WAN since honk-router-traffic, beside qosify, whose egress classifier attaches to tcx after the programs already there (patch 0034), or to `clsact` on a kernel without tcx. Which of the two attaches first changes with every restart of either and with every redial, which makes `pppoe-wan` anew. With honk first, qosify would classify none of the router's direct traffic and none of honk's connections to its nodes (network/tc-hook-order, "Pass-through returns continue the chain").

What the patch does: on the WAN egress the mark honk writes steers no route, as the route was chosen before the hook ran, so ending the chain protects nothing there. The direct verdict and the guard now return `TC_ACT_UNSPEC`, TCX's `NEXT`, and the direct verdict still writes its mark. Before routing, on the LAN ingress, a mark-bearing pass still ends the chain: there the mark is what steers the packet. The routing tests expect `NEXT` from `wan_egress` for a direct verdict and for a packet with honk's socket mark or the classified mark; the datapath design, in English and both Chinese pages, says why `wan_egress` is the exception.

Verification log: 2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1, bpf-linker 0.11.0): the three eBPF objects build and pass the script's own checks with the patch, and honk-core's tests compile against them. The routing tests run the programs with `BPF_PROG_TEST_RUN` as root and could not run there: the cloud's VM refuses the EXT programs of the routing slots (`BPF_PROG_LOAD`: `Operation not permitted`). On the emulated routers, network/tc-hook-order's test of the router's direct traffic on the WAN egress counts qosify's runs with honk attached before it.

### honk: a WAN's accept_ra of 0 left alone

Patch: `feed/net/honk/patches/008-fix-sysctl-leave-a-WAN-s-accept_ra-of-0-alone.patch`, for daeuniverse/honk.

Problem: honk pins `net.ipv6.conf.all.forwarding` to 1, with which the kernel ignores router advertisements on an interface whose `accept_ra` is 1, so it writes `accept_ra=2` on every WAN root to keep an RA-learned default route, and writes it again a second later. On an interface at 0 the kernel takes no advertisement with forwarding or without it, and the 0 says that user space handles them.

Why it matters here: on OpenWrt, odhcp6c reads the WAN's advertisements itself and netifd installs what it reports. honk binds `pppoe-wan` since honk-router-traffic; at 2 the kernel would configure the WAN beside them, with addresses and a default route of its own. The firmware sets `net.ipv6.conf.default.accept_ra=0` (`/etc/sysctl.d/20-honk.conf`), which `pppoe-wan` takes at every dial (network/transparent-proxy, "The WAN's IPv6 stays its DHCPv6 client's").

What the patch does: honk writes 2 only when the interface's `accept_ra` is not 0, or cannot be read; a 0 is left as it is. A unit test covers the choice, the test of the interface watcher starts from 1, the value honk raises, and the global reference, in English and both Chinese pages, says when honk writes.

Verification log: 2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1), honk-core's sysctl tests pass (`accept_ra_of_zero_is_left_alone` among them). On the emulated routers, network/transparent-proxy's test reads `accept_ra` on `pppoe-wan` while honk holds it, and the WAN's routes.

### honk: pooled connections from a lost address dropped

Patch: `feed/net/honk/patches/009-fix-pool-drop-connections-from-an-address-the-host-lost.patch`, for daeuniverse/honk.

Problem: honk keeps connections to its nodes in a pool: bare ones, connected to the node, for 60 s after their last use, and ready ones, whose handshake to a target is done, for 30 s. A connection keeps the local address it was dialed from. Once the host loses that address, the connection sends nothing more: the kernel finds no route from that source and only retransmits. The socket shows neither an error nor the node's close, so honk's checks before reuse keep it, and the flow that takes it waits out its timeout; a ready entry skips the handshake, so the flow's own request goes into it.

Why it matters here: every PPPoE redial gives `pppoe-wan` a new address, and the first proxied flows after it, the LAN's and, since honk-router-traffic, the router's own, could stall. PR run 47833075294 showed it on the R4S: the router's fetch of a proxied target shortly after a redial failed, and no connection for it reached the node (network/transparent-proxy, "The WAN after a redial").

What the patch does: on the network change honk's interface watcher reports, when a bound interface's addresses or the default route change, the pool drops every connection, bare or ready, whose local address is not among the host's (`getifaddrs`). A connection whose address cannot be read stays, and so does every one when the host's addresses cannot be read. Unit tests cover the drop and the read; the outbound design, in English and both Chinese pages, says when connections go.

Verification log: 2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1), the pool's tests pass, the two new ones among them. On the emulated routers, the redial test fetches a proxied target from the router twice before the redial, so that a ready connection is pooled, and once right after.

### honk: a crafted vmess link no longer ends the process

Patch: `feed/net/honk/patches/010-fix-deps-update-serde_json-to-1.0.157.patch`, for daeuniverse/honk.

Problem: honk's lockfile pins serde_json 1.0.154. Before 1.0.157, with its `raw_value` feature, which axum turns on, serde_json follows raw values nested inside a `Value` without its depth limit (RUSTSEC-2026-0650). The JSON of a `vmess://` share link has fields honk reads as a `Value`, so one crafted link overflows a worker's stack, and honk aborts.

Why it matters here: orbyt-proxy writes a subscription's links into honk's configuration as they are, after reading them with a serde_json that has the fix. A provider's crafted link would end honk at every start, for as long as the subscription holds it, and the check before the start with it.

What the patch does: serde_json moves to 1.0.157 in honk's lockfile, by version and checksum; its dependencies stay. That also fixes RUSTSEC-2026-0649 and RUSTSEC-2026-0659, which honk does not reach. A unit test parses a subscription of a crafted link and a valid one: only the crafted link's node is lost.

Verification log: 2026-12-24, in the cloud (x86_64 Linux, Rust 1.99.1), honk-config's own `Node::from_share_link` on a thread with a tokio worker's stack, 2 MiB: with 1.0.154 a link of 51 KB ends the process (`fatal runtime error: stack overflow, aborting`), with 1.0.157 it is refused, as is one of 2.2 MB. The new unit test passes with the patch.

### honk: the first of node entries that dial alike

Patch: `feed/net/honk/patches/011-fix-config-keep-the-first-of-node-entries-that-dial-alike.patch`, for daeuniverse/honk.

Problem: honk knows a node by what it dials, whatever its name and the order of its link's settings. It refuses a whole configuration in which two entries are one node to it (`duplicate-node-id`).

Why it matters here: orbyt-proxy writes the nodes of the subscriptions into honk's configuration, and providers list one server twice. The engine gives honk one entry for the links that it knows to be one node to honk (proxy-chains D3), but which those are is honk's to say, and may change with it: a difference between the two must not cost the proxy.

What the patch does: the parser drops the later entry with the warning `duplicate-node-entry`, as it drops a malformed link, and keeps the first. Duplicates that it cannot settle, two chains of the same hops among them, are still refused. Unit tests cover both.

Verification log: 2026-12-24, honk 0.1.0-beta.8 (x86_64 Linux, Rust 1.99.1): honk-config's tests pass, and honk-core's of its startup, its reloads, its subscriptions and its native API, but for those that need IPv6, which the machine lacks. Without the patch, `honk-core check` refuses two links that differ in `allowInsecure` alone, and a configuration with every node of orbyt-proxy's corpus of links; with it, honk would start with both, and names each entry it drops.

### sing-box: a failed DNS exchange answered

Patch: `feed/net/sing-box/patches/001-dns-Answer-a-failed-exchange-with-SERVFAIL.patch`, for SagerNet/sing-box.

Problem: a query that a client sends sing-box gets no answer when its exchange fails, though sing-box knows within milliseconds that no server can be reached: over UDP it sends nothing, over TCP it closes the connection. The client waits for its timeout, and so does a forwarder in front of sing-box.

Why it matters here: dnsmasq asks the backend's resolver first and the WAN's resolvers next. Without the WAN, or with no node that answers, dnsmasq learned nothing from sing-box, and the LAN's names waited for their clients' second query (network/dns).

What the patch does: the client gets SERVFAIL, as from any resolver, and dnsmasq goes on to its next server. A query that a rule drops still gets no answer. Unit tests cover both.

Verification log: 2026-12-24, sing-box 1.14.11 (Go 1.27.5, x86_64 Linux): the package's tests and `go vet` pass. A query to a sing-box without a route to its DNS server is answered with SERVFAIL within a millisecond; without the patch, dig times out.

### sing-box: a failed rule-set update retried within a minute

Patch: `feed/net/sing-box/patches/002-rule-set-Retry-a-failed-update-within-a-minute.patch`, for SagerNet/sing-box.

Problem: a remote rule-set whose update fails is updated again only after a whole update interval, a day by default. One that started from its `initial_path`, or from an old cache, before the network was up keeps that content for a day. The wait before the first update also counts from the time of the cached copy, by a clock that may be behind it: a device without a battery for its clock waits as much longer.

Why it matters here: orbyt-proxy gives every remote rule-set the empty one of the package as its `initial_path`, so that sing-box starts without the WAN (network/transparent-proxy). The rules must match soon after the WAN is there.

What the patch does: an update that failed is tried again after a minute, or after the update interval where that is shorter, and the first update waits for one interval at most. Unit tests cover both on a simulated clock.

Verification log: 2026-12-24, sing-box 1.14.11 (Go 1.27.5, x86_64 Linux): the package's tests and `go vet` pass. A sing-box whose configuration has the empty rule-set as `initial_path` and an address without a route starts within 0.1 s and asks for the rule-set again every 60 s; without `initial_path` it does not start.

## Prepared for upstream, not carried

### EROFS compression algorithm

Patch: `docs/upstream/0001-build-make-the-EROFS-compression-selectable.patch`, for openwrt/openwrt.

Problem: `include/image.mk:110` tests `CONFIG_EROFS_FS_ZIP_LZMA`, but that symbol does not exist; the Kconfig option is named `KERNEL_EROFS_FS_ZIP_LZMA`. So the LZMA branch never runs, and every EROFS image is in fact compressed with lz4hc.

Why it matters here: this project's images are EROFS (firmware/rootfs), with the compression it chose, lz4hc; it does not depend on the patch.

Why a rename alone is not enough: `KERNEL_EROFS_FS_ZIP_LZMA` has no prompt and defaults to y when EROFS is enabled. With only the rename, every EROFS build would **silently switch to LZMA**, and this project's images would change with it, whereas we chose lz4hc.

What the patch does: it adds a `compression` choice that defaults to lz4hc, matching the current actual behavior; choosing LZMA also selects the kernel's LZMA support. `image.mk` now tests this choice instead.

Verification log: 2026-09-28, it applies cleanly with `git am` onto openwrt `1019293`, as pinned then, with the F2FS one below.

### Kernel options for F2FS compression

Patch: `docs/upstream/0002-config-kernel-add-F2FS-compression-options.patch`, for openwrt/openwrt.

Problem: fstools can format the overlay as compressed f2fs via `fstools_overlay_compression_type=`, but `config/Config-kernel.in` has no matching `KERNEL_F2FS_*` options, so the build configuration cannot select them.

Why it matters here: it does not depend on this patch; instead, the upstream-native kernel config overlay (`config/kernel.config` → `env/kernel-config`) provides the same options. Once upstream accepts the patch, we can switch back to `CONFIG_KERNEL_F2FS_*` in the seed.

What the patch does: it adds `KERNEL_F2FS_FS_COMPRESSION` and each algorithm option beneath it (LZO, LZO-RLE, LZ4, LZ4HC, ZSTD). The kernel defaults all of these options to y, and if any of them has no value the build stops, so each one needs a matching `KERNEL_*`. F2FS selects the libraries of the algorithms it compresses with, which are modules when f2fs is one, so `kmod-fs-f2fs` depends on the kmods that hold them (`kmod-lib-lzo`, `kmod-lib-lz4`, `kmod-lib-lz4hc`, `kmod-lib-zstd`), each under its option.

Verification log: 2026-09-28, this patch and the EROFS one above apply cleanly with `git am` onto openwrt `1019293`, as pinned by the lock.

2026-10-05: on `1019293`, `make defconfig` for the NanoPi R4S with `kmod-fs-f2fs` as a module and `KERNEL_F2FS_FS_COMPRESSION` selects `kmod-lib-lz4` and `kmod-lib-zstd`, the algorithms on by default, and neither LZO's nor LZ4HC's kmod. Before submitting: build f2fs as a module with every algorithm on and check that `f2fs.ko` loads with the selected kmods (this project builds F2FS into the kernel).
