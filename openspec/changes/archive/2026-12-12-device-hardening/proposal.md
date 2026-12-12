# Proposal

## Why

On 2026-12-11 the maintainer asked for the project to be searched for vulnerabilities ("派3个代理进去找漏洞和还没有现代化的地方吧"), and on 2026-12-12 for every finding to be fixed in the most thorough way ("全部按最优雅彻底美观现代地修复"), with no compatibility burden: the first stable release may be withdrawn ("允许撤回第一个稳定版，不考虑兼容性包袱。只追求完美修复。"). The device-side audit found:

- **The health check knows only ports 22 and 80.** A configuration that moves the web interface, as the maintainer's moves it to 20080 and 20443, fails the `web` check on every trial boot: three reboots, and U-Boot rolls the upgrade back. No upgrade can ever stay.
- **WireGuard's exemption is a port, not WireGuard.** honk's entry sends `l4proto(udp) && sport(51820)` direct before the configuration's rules, for every packet honk routes: a LAN host, a container or a tailnet device that sends UDP from port 51820 leaves direct, from the router's own address, whatever the rules say.
- **zsh's completion dump is a fixed name in `/tmp`.** compinit sources the dump it finds without asking who owns it: another user who makes `/tmp/.zcompdump-root` first runs code as root at root's next login.
- **The router's copy of a push is made in `/tmp`.** `rm -rf /tmp/orbyt-push && mkdir -p /tmp/orbyt-push/new` leaves a moment in which another user can make the directory, or a link by its name, that root then writes the push's secrets into.
- **An unsigned image can be forced.** sysupgrade's own signature check makes a bad image invalid but forceable: `sysupgrade -F` and the web interface's "Force upgrade" write it.
- **The data disk is mounted without `nosuid,nodev`**, while SMB users and the containers' volumes write to it, and it can be prepared on another machine.

## What Changes

- **The health check reads the ports** of the SSH server (each enabled dropbear instance's `Port`) and of the web server (`uhttpd.main`'s `listen_http` and `listen_https`) from their configuration; a server passes when it listens on one of them (orbyt-ab `PKG_RELEASE` 8).
- **WireGuard goes direct by honk's bypass mark.** `92-orbyt-services` gives `wg0` `fwmark` 0x100, honk's mark for its own connections, which honk's WAN egress lets leave as they are; `honk.sh` publishes it as `HONK_BYPASS_MARK`. The port rule, the init script's reading of the network configuration and its trigger on it go, and so does the config push's reload of honk after the network's (honk `PKG_RELEASE` 6).
- **zsh's completion dump** is in the user's own cache, `${XDG_CACHE_HOME:-~/.cache}/zsh/zcompdump`, in a directory of mode 700 (zsh-plugins `PKG_RELEASE` 2).
- **The router's copy of a push** is `/var/run/orbyt-push`, where root alone makes entries.
- **An image without a valid signature is broken**, not invalid: orbyt-ab's image check returns 74 for it, which no forced upgrade writes.
- **The data disk is mounted `nosuid,nodev`** (orbyt-data `PKG_RELEASE` 5).
- Documents: `docs/ops.md`, `docs/services.md`, `docs/release-flow.md` (a dev image goes onto a router by trusting its build's key), `docs/ab-layout.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/health-check`: the SSH and web servers are checked on the ports their configuration names.
- `network/transparent-proxy`: WireGuard's own packets go direct by their mark; a LAN host's from the same port go by the rules.
- `firmware/ab-upgrade`: a forced upgrade does not write an image without a valid signature.
- `storage/data-disk`: the data disk is mounted `nosuid,nodev`.

## Impact

- `feed/utils/orbyt-ab` (health check, image check), `feed/net/honk` (init, `honk.sh`), `feed/utils/zsh-plugins`, `feed/utils/orbyt-data`, `files/etc/uci-defaults/92-orbyt-services`, `files/lib/upgrade/orbyt-release.sh`, `scripts/config-push.sh`, `scripts/config-push.d/device.uc`.
- Tests: `tests/firmware/test_health_check.py`, `tests/firmware/test_ab_upgrade.py`, `tests/network/test_transparent_proxy.py`, `tests/storage/test_data_disk.py`, `tests/ops/test_config_push.py`.
- No migration: a router upgraded with its configuration kept keeps `wg0` without the mark and the data disk's old options; a fresh configuration, as the factory image brings, has both. The release manifest's version and rollback protection are the release chain's change, not this one.
