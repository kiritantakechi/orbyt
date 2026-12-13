# Design

## Context

- procd starts every service as root with the full capability set it holds. Its instance parameters `user`, `group`, `capabilities` (an OCI-style JSON file of capability sets) and `no_new_privs` take effect through ujail, the jail procd runs an instance under when the instance has a `jail` (`procd_add_jail`). Where ujail is not installed, procd switches the user itself and ignores the rest.
- procd-ujail is a default package of every target with seccomp (`include/target.mk`), so it is in both boards' images.
- honk's own documentation lists what its startup takes: BPF, the network's administration, a network namespace, mounts, sysctls and transparent sockets.

## Decisions

### D1. procd's jail without namespaces

Each daemon gets `procd_add_jail <name>` with no namespace option: ujail then makes no namespace and only drops privileges, and runs the daemon as its child, which procd's instance process id (ujail's) does not name. ujail starts only with a namespace, a capability set or a seccomp filter to apply, so every daemon has a capability file, an empty one for cloudflared. ujail gives the daemon the instance's environment variables alone, which procd names on ujail's command line (names, not values, so a token stays off every command line) and passes in ujail's own environment; there is no `PATH`. Neither daemon runs a program by name on the paths it takes here: honk falls back to `sysctl` only where `/proc/sys` cannot be written, tailscaled names `ip` only in its tests and runs `/sbin/modprobe` by its path, and the shell of `honk-start` has a default `PATH` of its own.

The tests read a daemon's privileges from `/proc/<pid>/status`, finding each daemon as its jail's child: by name, busybox's `pidof` also finds a process that runs the same file, as tailscale's CLI does tailscaled's.

Alternatives: `user` and `group` without a jail drop cloudflared's capabilities too, but set no `no_new_privs` and leave honk's and tailscaled's sets whole; systemd-style hardening has no equivalent in procd.

### D2. honk and tailscaled stay root, with an allow-list

Both keep root's user: their state, sockets, bpffs pins and the cgroup files honk-start writes are root's, and root owns them without `CAP_DAC_OVERRIDE`. The capability sets are allow-lists, bounding, effective and permitted alike, with no inheritable or ambient capability: a program they run as root gets the bounding set and no more.

- honk: `CAP_BPF` and `CAP_PERFMON` (its tc, cgroup, sock_ops and fentry/fexit programs, its perf events), `CAP_NET_ADMIN` (tc hooks, netlink, nfqueue, `SO_MARK`, transparent sockets), `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE` (a configuration may listen below 1024), `CAP_SYS_ADMIN` (the mounts of `/run/netns` and its own network namespace, and `setns` into it).
- tailscaled: `CAP_NET_ADMIN` (its device, routes, rules, nftables, `SO_MARK`), `CAP_NET_RAW` (disco's raw socket, `SO_BINDTODEVICE`), `CAP_NET_BIND_SERVICE`. Without `CAP_SYS_MODULE` it cannot load tun itself, which it tries only when the device cannot be made; kmod-tun, a dependency, is loaded at boot. Tailscale SSH, which Orbyt does not enable, would need the capabilities to switch users as well.

Neither reads another user's `/proc/<pid>` any more without `CAP_SYS_PTRACE`: honk only for the Clash API's process paths, which Orbyt builds without; tailscaled only for its optional list of listening services.

### D3. cloudflared as a user of its own

cloudflared gets `USERID:=cloudflared:cloudflared`, a dynamic id that base-files allocates from 32768 at the image's build. An upgrade restores the old configuration's `/etc/passwd`, `/etc/group` and `/etc/shadow`, and preinit appends the lines the new image has and the backup lacks (`missing_lines` in base-files' `80_mount_root`), so the user comes with the upgrade that brings it. The token stays in the connector's environment, which its user and root read. A locally managed tunnel's files in `/etc/cloudflared` are given to the group to read at each start, and a configured log file to the user to write.

### D4. No seccomp filter and no file-system jail yet

A seccomp filter needs each daemon's system calls over all it does on this router (procd-seccomp's trace mode, `utrace`), and a read-only root with mounts needs each file it reads; both differ by configuration (honk's nodes, Tailscale's features). They can follow per daemon, with that record.

## Risks / Trade-offs

- A capability a rarely used path needs fails that path alone, as an error of the daemon. The suites run each daemon's paths that Orbyt configures: the transparent proxy, the tailnet with subnet routes and an exit node, the tunnel's dial.
- `pidof` and the tests' `/proc` reads see the daemon; tools that take procd's instance process id see ujail, which forwards every signal to the daemon.
