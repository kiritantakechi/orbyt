# Proposal

## Why

The app Pod sometimes does not come back after the data disk was pulled out and plugged in again. CI met it three times, in builds 49787153075 (2026-12-16), 50419279516 (2026-12-19) and 50792415313 (2026-12-21), each time in a test that pulls the disk out right after one that leaves the Pods starting.

The cause is on the router, not in the tests. podman keeps its records on the data disk and the state of what runs in RAM. When the disk goes while podman starts a Pod, podman fails to write its record and dies without cleaning up, and what it left in RAM outlives the disk: the next start finds the container already in crun, or its address already allocated, and fails. Nothing clears that state but a reboot; a restart of the service fails the same way.

The containers that ran when the disk went are no better off: they run on, over a filesystem that is gone, and serve nothing of it.

On 2026-12-22 the maintainer asked for the fix.

## What Changes

- **The containers end with the data disk.** On the disk's unmount, `orbyt-containers` ends whatever podman runs and removes what podman keeps in RAM, as a power cut does. The disk's mount starts the Pods as before, now always as after a boot.
- **Tests that pull the disk out** while a Pod runs, and while podman starts one, held at the point where the start before this change always failed.
- `docs/services.md`: what the containers do without the disk, and what a removal in use costs.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `storage/data-disk`: the containers follow the data disk (new requirement).

## Impact

- `feed/utils/orbyt-containers`: the `abandon` command of `orbyt-containers` and of its init script, and the unmount trigger.
- Tests: `tests/storage/test_data_disk.py`.
- CI: a change to `feed/` starts the full build on every push; the storage suite runs the new tests on both boards.
- A container started by hand (`podman run`) ends with the disk too, and is not started again, as after a reboot.
