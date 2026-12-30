# Design

## Context

See `proposal.md` for motivation and scope. OpenWrt's `dnsmasq` 2.93 connects its UDP sockets to upstream servers and reads them when `poll()` reports an ICMP error, and Orbyt puts the proxy's loopback resolver ahead of the WAN's with `strictorder`. The proxy backends share one procd lifecycle (`orbyt-proxy-backend.sh`), which picks the state directory on every start and reload.

## Goals / Non-Goals

**Goals:**
- Keep DNS and DHCP running through any order of network events and closed upstream ports.
- Keep the proxy running whenever the data disk is absent, full, or read-only.
- Keep names chosen by other devices from running scripts in an administrator's session.

**Non-Goals:**
- Moving the proxy's state back to the data disk at the moment space becomes available; the next start or reload does it.
- Repairing the ownership of a state directory copied from another system.

## Decisions

### D1. Fix `dnsmasq` at both ends of the lost error

A connected UDP socket reports a pending ICMP error once, to whichever call comes first. When a route event makes `resend_query()` run between `poll()` and `reply_query()`, `send()` takes the error and `recvfrom()` waits for a packet that never comes. Non-blocking sockets alone end the hang but lose the query, because the resend that took the error sent nothing. `resend_query()` therefore treats `ECONNREFUSED` as `reply_query()` does, as the server's refusal, and the query moves on to the next server.

Alternatives considered: sending the query once more and waiting for the next error loses it at a remote server, because Linux hosts limit the rate of ICMP errors. Skipping `reply_query()` after a resend would depend on the order of events in the main loop and leave the sockets blocking for the next such case.

### D2. Carry the netlink fix as its own patch

The endless loop after `ENOBUFS` in `enumerate_interfaces()` has the same symptom but another cause, in another file, and upstream reviews one fault per patch.

### D3. Backport upstream's LuCI fixes unchanged

The three upstream commits keep their authorship and messages, so the weekly upstream bump drops them once the pin passes them. Moving the pin instead would pull every other LuCI change since into the release.

### D4. Decide by writing, outside the state directory

`orbyt_data_writable` writes 1 MiB to an unlinked temporary file in the data disk's root-owned top-level directory. Root passes `[ -w ]` on every filesystem in BusyBox, and `/proc/mounts` tells nothing about a full disk. The probe stays out of the state directory because user `sing-box` owns it and could place a symbolic link where root writes. The file is unlinked before the write, so an interrupted start leaves an empty file at most.

Alternative considered: letting the backend fail and retrying in RAM would need the exit reason of each backend and delay DNS by a failed start.

### D5. Restart the backend when its state directory changes

procd answers every change of a running instance with its `reload_signal`, a changed command included, and neither backend moves its state on `SIGHUP`: `sing-box` keeps the directory of its command line, and `honk` rejects the reload, which would freeze its configuration from the moment a disk fills up. `start_service` therefore records the directory it registers in `/var/run/<backend>.state` and ends an instance that has another one, running or waiting to respawn, before it registers the new one. It does so only after the new configuration has passed its check, so a broken configuration never stops a running proxy.

Alternative considered: a procd patch that restarts on a changed command despite `reload_signal` would change every service that sets one.

## Risks / Trade-offs

- A disk with less than 1 MiB free counts as full, so state that would still fit goes to RAM. The proxy rebuilds its caches from the network.
- State in RAM is lost at the next reboot, as without a data disk.
- procd restarts a crashed backend with the directory it was registered with. A backend that crashes after the disk stops taking writes stays down until the hourly `orbyt-proxy update` reloads it.
