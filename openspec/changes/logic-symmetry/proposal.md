# Proposal

## Why

A scan of the whole repository for logic errors found places where one half of a pair behaves unlike the other: a node whose link asks for TLS in one spelling was dialed without it, a certificate pin was honored for one protocol and ignored for the next, a record that defends the router's name in mDNS came too late for the host that asks, and a failed step on the device left the previous boot's answer in place. The same scan found code that says one thing in several ways.

## What Changes

- **Dial a node with the protection its link asks for**: both backends read TLS and REALITY from the same facts of a link, take the certificate's name from `host` where `sni` is missing, and leave out a node whose certificate pin or ECH the backend cannot apply.
- **Defend the router's name in time**: answer an mDNS probe again after 250 ms instead of one second.
- **Leave no stale environment location**: a boot that cannot write `/etc/fw_env.config` removes it.
- **Refuse a push that would change the proxy's backend**: the selection alone switches nothing on the router.
- **One way for each thing**: secrets checked by one helper in `config-push`, one reading of flags and authorities in `orbyt-proxy`, one walk of its groups, one way to run a command in the tests.
- **Documents that match the code**: what the fallback slot does after a failed trial, when a cut-off push is undone, and what `unless` excludes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/proxy-engine`: a node keeps the protection its link asks for.
- `firmware/boot-rollback`: an environment location that cannot be recorded leaves none.
- `ops/config-push`: a cut-off push is undone once the data disk is back, and the proxy's backend is switched on the router alone.
- `services/file-sharing`: the router's name is defended within a probe's interval.

## Impact

- Daemons: `crates/orbyt-proxy/`, `crates/orbyt-discovery/`.
- Firmware: `feed/utils/orbyt-ab/`, `feed/utils/orbyt-containers/`, `feed/utils/orbyt-daemons/`, `feed/utils/orbyt-sync/`, `feed/luci/luci-theme-corona/`.
- Scripts and documents: `scripts/config-push.sh`, `scripts/check.sh`, `docs/ab-layout.md`, `docs/ops.md`.
- Tests: `tests/orbyt_tests/`, `tests/unit/`, and the modules that run host commands.
- CI: the change triggers `check.yml` and the full `build.yml` pipeline on both boards.
