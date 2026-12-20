# Proposal

## Why

The LAN's names are under `lan`, the domain dnsmasq's package ships (`option domain 'lan'`, `option local '/lan/'`), which the image never changed: the router is `orbyt.lan`, and a host is `<host>.lan` by the name it gives with its lease. `lan` is a name no one reserved: the root zone could delegate it some day, and the LAN's names would then stand in the way of a real domain's, or leak towards it.

ICANN's Board reserved `internal` for private networks on 2024-07-29 (resolution 2024.07.29.06, after SSAC's SAC113): it is never to be delegated, so a name under it can only be a private network's. On 2026-12-16 the maintainer chose it: "可以，改成internal吧，遵从标准。" (yes, change it to internal, to follow the standard).

## What Changes

- **The LAN's domain is `internal`.** `89-orbyt-name`, which already gives the image its hostname, sets dnsmasq's domain to `internal` and the domain it answers alone to `/internal/` while the configuration holds the package's `lan` and `/lan/`, on a fresh configuration and on one an upgrade carried over alike. A domain an administrator chose stays.
- **A name under `internal` never leaves the router**: dnsmasq answers the names it holds and NXDOMAIN for the rest, never asking honk or the WAN's resolvers, as it did for `lan`. This becomes a requirement with tests.
- LuCI's release page names the router `orbyt.internal` after an upgrade without its settings.
- `docs/ops.md` (a new router's names), `docs/services.md` (the VPNs' names, the tailnet's split DNS for `internal`), `docs/conventions.md` (dnsmasq's domain as a default for one option).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/dns`: the LAN's local names are under `internal` (two requirements' text and scenarios), and the domain becomes a requirement of its own: names under it answered locally alone, and an upgraded configuration that holds `lan` moved to it.

## Impact

- `files/etc/uci-defaults/89-orbyt-name`; `feed/luci/luci-app-orbyt/htdocs/luci-static/resources/view/orbyt/releases.js` (LuCI's package takes its version from luci.mk).
- Tests: `tests/orbyt_tests/model/image.py` (`DEFAULT_DOMAIN`), `tests/network/test_dns.py` (the LAN's names, a name under `internal` no host holds, an upgrade from `lan`), `tests/services/test_vpn.py` (the names the VPNs' devices resolve).
- CI: a change to `files/` starts the full build on every push; the network suite runs the new tests on both boards, and the PR drill compares a router upgraded from main with a fresh install, both now on `internal`.
- A device or a bookmark that names a host under `lan` reaches it under `internal` from the router's upgrade on: a device that takes its domain from DHCP learns it at its next lease, and a bare host name resolves either way. A tailnet whose split DNS names `lan` should name `internal` instead. The private repository sets no domain, so the router there follows the image.
