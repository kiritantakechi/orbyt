# Proposal

## Why

On 2026-12-13 the maintainer asked where Orbyt could still be modernized ("你觉得现在哪里还有可以现代化升级的") and chose every proposal of the survey, each in a pull request of its own ("11 项全部做"). This change is the fourth: least privilege for the daemons that face the network.

honk, tailscaled and cloudflared run as root with every capability, as procd starts any service. cloudflared is an outbound client that needs no privilege at all, and honk and tailscaled need a few capabilities, not all forty-one. procd can drop the rest through its jail (procd-ujail, in the image by default), which no Orbyt service uses yet.

## What Changes

- **cloudflared** (packages patch 0042) runs as a user and group of its own, `cloudflared`, with no capability and `no_new_privs`.
- **tailscaled** (packages patch 0043) stays root with `CAP_NET_ADMIN`, `CAP_NET_RAW` and `CAP_NET_BIND_SERVICE` alone, and `no_new_privs`.
- **honk** (the feed's package) stays root with `CAP_BPF`, `CAP_PERFMON`, `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE` and `CAP_SYS_ADMIN` alone, and `no_new_privs`.
- Each gets procd's jail without namespaces: ujail applies the user, the capability set (`/etc/capabilities/<name>.json`) and `no_new_privs`, and runs the daemon as its child.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/cloudflare-tunnel`: the connector without privileges (new requirement).
- `services/vpn`: tailscaled with a VPN's capabilities alone (new requirement).
- `network/transparent-proxy`: honk with its datapath's capabilities alone (new requirement).

## Impact

- `patches/packages/0042`, `0043`; `feed/net/honk` (`files/capabilities.json`, `files/init`, `PKG_RELEASE` 8).
- Tests find each daemon as its jail's child (`orbyt_tests.device.privileges.daemon`, the connector through `orbyt_tests.services.tunnel.connector`), and read its privileges from `/proc/<pid>/status` (`orbyt_tests.model.privileges`).
- `docs/patches.md`: the write-ups of 0042 and 0043; `docs/services.md`: each daemon's privileges.
- CI: patches and the feed change, so the pull request runs the full build; the network and services suites run against the jailed daemons.
