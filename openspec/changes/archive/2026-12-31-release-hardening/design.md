# Design

## Context

See `proposal.md` for motivation and scope. Both proxy backends take the traffic of the LAN, the containers, and the VPNs ahead of `fw4`'s forward chain and dial it again from the router. The writable layer is an F2FS overlay on the system disk. `procd` runs the commands of its triggers one at a time, a second after the event, so a command may run when the disk that left is back.

## Goals / Non-Goals

**Goals:**
- Keep the firewall in charge of private networks and of the router under every model.
- Fail closed: a firewall, a disk, or a list that fails leaves the router with less access, not with more.
- Come back without help when a disk or the WAN returns.

**Non-Goals:**
- Proxying private networks. A model that names one in a rule keeps rendering, and the rule has no effect.
- Making the router fully usable while its system disk is full.
- Fixed port names on the NanoPi R6S: the names do not swap with the current kernel, and a rename by PCIe path would break the emulated board.

## Decisions

### D1. Private networks ahead of the model's rules

A rule by domain matches the name a client sends, and a client may send any name to any address. A `direct` rule then makes the backend dial the address itself, from the router, which `fw4` accepts as the router's own traffic. Under `sing-box` the same dial also leaves through the main routing table and misses the tailnet and the WireGuard peers. The firmware's rules, which both backends evaluate first, therefore end with one for the private networks that returns the flow to the kernel. `ORBYT_PROXY_PRIVATE` holds the networks once for both.

The router's own WAN address is no private network. `sing-box` leaves every local address to the kernel already. `honk` did so for UDP alone, so honk patch 012 extends its check to TCP connections to a local socket.

Alternative considered: warning about a model without a private rule on top would leave the hole to whoever writes the model.

### D2. An empty answer for a rejected name

`sing-box`'s `reject` action answers `REFUSED`, which `dnsmasq` takes as a failing server and passes the query to the WAN's resolvers. The `predefined` action answers `NOERROR` without records. `honk` answers the same.

### D3. A list that matches nothing instead of an empty list

`sing-box` drops a whole rule whose rule-set has no rules. The file that stands in for a list until it is fetched therefore holds one rule, for the name `list.invalid`, which RFC 6761 reserves. The rule-set exists, matches nothing real, and leaves the other matchers of the rule in force. `honk` treats a missing list this way itself.

### D4. Backport `firewall4`'s fallback

Upstream's commits of 2026-12-29 load a fallback when nftables refuses the ruleset and none is in place. The two backports move the pin to upstream's HEAD, so the weekly bump drops them. The fallback has `input` and `forward` chains but no `output` chain, and the health check asks for that one.

### D5. Withhold space at every boot

`overlayfs` needs free blocks for its work directory, and without them `mount_root` falls back to RAM, with the image's settings and an empty root password. F2FS counts `reserved_blocks` as used for every writer, `root` included, until the filesystem is unmounted. A preinit hook sets it right after `mount_root`, so no service runs without it. `libuci` renames its temporary file only after every write and the `fsync` succeeded.

Alternative considered: F2FS's `reserve_root` mount option keeps blocks for `root` alone, and nearly every writer on the router is `root`.

### D6. Restart on unmount

`ksmbd`'s unmount trigger asked for a reload, which compares configurations and does nothing when the disk is back already, while the kernel server holds the mount that is gone. The trigger now restarts the service. The proxy's `start_service` registers its triggers before it reads where the state goes, so an event during a long start is queued behind it, and it starts over once when the state directory disappears underneath it.

### D7. Fetch on WAN up in the background

`netifd` runs one hotplug script at a time and a fetch may take a minute, so the script starts `orbyt-proxy update` in the background. The engine's lock orders it with the hourly run, and a subscription that is not due costs nothing.

## Risks / Trade-offs

- A model that proxies a private network on purpose, such as a company network behind a node, no longer works. The VPNs cover that case.
- The reserve takes 4 MiB of about 900 MiB from the writable layer.
- A data disk that unmounts ends every SMB session, also when it is back at once. The sessions are bound to a dead mount in any case.
- After a failed ruleset the LAN is offline until the configuration is repaired. Before, it was online without a firewall.
- DNS over TCP through a node adds a round trip to the first query of a connection.
