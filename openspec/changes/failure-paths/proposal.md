# Proposal

## Why

Every part of the firmware works when each step before it worked. Reading the whole repository for what happens when one did not, a power cut between two writes, a WAN on another device, a server that answers late, a client that goes away, a daemon that crashes a seventh time, found places where a small failure takes the network, an upgrade or the configuration with it, and places where a failure is reported as success. The router is not installed anywhere yet, so this is the time to close them.

## What Changes

- The U-Boot environment always names a slot that boots, the configuration an upgrade carries over is on the disk before its backup goes, and the health check looks at what a LAN needs: its addresses, its names, its firewall and a disk that keeps its settings, never at the WAN.
- The LAN's IPv4 is translated by einat or by the firewall, whichever can, on any WAN device; a name is resolved at once while the proxy's DNS does not answer; the proxy's backends start without a WAN, come back after any number of crashes, and one ends before the other starts.
- The proxy's engine fetches from slow servers within one deadline, keeps its last good copy of a subscription against every answer that is none, and leaves out a node its backend refuses, by name, instead of losing the whole configuration to it.
- A push runs on the router by itself, keeps what it applied only once the workstation reaches the router anew, and otherwise puts it back; what leaves the repository leaves the router.
- The daemons take any input without ending; the terminal goes on after a lost connection; the web interface answers while a page's command runs, and a page knows that an upgrade runs.
- Carried patches: a mapping deleted on the UPnP page is the one chosen, file sharing goes on through another service's change, a disk mounted while its service starts is taken, and ingress shaping leaves the proxy's programs their packets.
- The build and the release fail where they passed over something: an image that could not be signed, a kernel module without its code, an older apk at the signing, a pin nothing watches.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/ab-upgrade`, `firmware/ab-slots`, `firmware/boot-rollback`, `firmware/health-check`
- `storage/data-disk`
- `network/nat`, `network/dns`, `network/transparent-proxy`, `network/proxy-engine`, `network/tc-hook-order`, `network/port-mapping`
- `ops/config-push`, `services/containers`, `services/file-sharing`, `services/web-terminal`, `firmware/web-pages`, `firmware/web-theme`, `release/device-sync`
- `release/signing`, `release/publishing`, `release/upstream-bump`, `build/ci`, `quality/code-standards`, `testing/harness`

## Impact

`feed/`, `crates/`, `files/`, `scripts/`, `patches/`, `nix/`, `.github/`, `tests/`, `docs/`. CI builds everything: the toolchain's archive stays unless a patch to a host tool changes, and every suite runs on both boards.
