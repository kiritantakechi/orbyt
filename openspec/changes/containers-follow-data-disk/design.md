# Design

## Context

- podman's storage and database are on the data disk (`/mnt/data/containers/storage`). In RAM are the engine's state (`/run/libpod`, with the file that says it was set up since the boot), its locks (`/dev/shm/libpod_lock`), the storage library's run root (`/run/containers/storage`), the networks' allocated addresses (`/run/containers/networks`), crun's containers (`/run/crun`) and the network namespaces (`/run/netns`). After a boot, all of these are gone, and podman takes its records for a system that starts anew.
- A removed disk is unmounted lazily: a process that uses it keeps the old filesystem, on which every access fails, and the disk mounts again as another instance.
- procd's unmount triggers (patches/openwrt 0035 and 0036) run a service's command once its mount point is unmounted. procd runs its triggers' commands one at a time, in order, so the unmount's command may run only once the disk is back, but always before the mount's.
- The start that fails, reproduced on the R4S's image in QEMU: podman killed between the allocation of the Pod's address and its record on the disk leaves "requested ip address 10.0.10.10 is already allocated", as in two of the three runs. That start failed every time, and a restart of the service failed alike.

## Goals / Non-Goals

**Goals:**
- The declared Pods run again once the data disk is back, whatever podman was doing when it went, without a reboot.
- Nothing runs on from a data disk that has gone.

**Non-Goals:**
- Saving what a container had not written out: the disk is gone.
- A stop or a restart of the service with the disk in: it stops the Pods in order, as before, and leaves the containers started by hand alone.

## Decisions

### D1. The disk's removal is a power cut

`orbyt-containers abandon` kills the service's own run, podman and its helpers, and everything in podman's cgroup, unmounts the network namespaces, and removes podman's and crun's state in RAM. What podman then finds is what it finds after a power cut: its records on the disk and nothing in RAM, a case it handles by itself. The logins to registries (`/run/containers/0`) are the administrator's and stay.

Alternatives considered:
- Stopping the containers in order: podman reads its records first, and they are gone with the disk.
- Clearing the state as the Pods start: the containers would run on over the filesystem that is gone for as long as the disk is out, and every start, also one with the disk in place, would have to tell a state left behind from a live one.
- Starting again after a failure: the state that fails the start is still there, so every start fails alike.

### D2. A command of its own for the unmount

The unmount's trigger runs `abandon`, not `restart` or `stop`, which look at whether the disk is mounted: run late, once it is back, they would ask podman on the new mount to stop in order what runs on the old one. `abandon` looks at nothing, takes no lock that a hanging command may hold, and the mount's `restart` comes after it. The log service does the same (`stop_file`, patches/openwrt 0065).

### D3. The test holds podman where the start failed

The test stops podman (SIGSTOP) as the Pod's link joins the bridge, when its address is allocated and not recorded, pulls the disk out, and kills podman if the router has not. Without the change, the Pod's next start then fails every time; the runs in CI met it by chance.

## Risks / Trade-offs

- [podman moves its state in RAM to other paths in a later release] → the test of D3 fails on the bump that brings it.
- [A brief loss of the disk, such as an enclosure that resets, ends the containers] → they had lost their files already; they start again with the disk.
