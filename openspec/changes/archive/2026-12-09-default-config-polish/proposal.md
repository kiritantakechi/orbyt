# Proposal

## Why

On 2026-12-09 the maintainer asked for a quality pass over what a router starts with: the image's defaults and the private repository config-init starts, the addresses among them and honk's initial configuration above all. The pass found:

- Two honk templates, the image's (`/etc/honk/config.dae`) and config-init's (`scripts/config-init.d/honk/config.dae`), worded apart, neither of which any test ran honk on. Each left honk's DNS upstream and the routing of private addresses to honk's built-in behaviour, and neither showed where the nodes go or how the rules change once there are some.
- dnsmasq asks honk first and the WAN's resolvers after it (r4s-ebpf-datapath D7), but since honk binds the WAN (honk-router-traffic D1), its queries to those resolvers go into honk's DNS too: while honk's DNS does not answer, the fallback goes with it.
- `log_size` (64 MiB, the rotation size of the log on the data disk) also sizes logd's buffer in memory while `log_buffer_size` is unset: the log is kept twice, 64 MiB of it in memory.
- No time zone: the router keeps UTC, so its daily jobs, the snapshots at 03:17 and the release sync at 04:43, run at 11:17 and 12:43 in the maintainer's time.
- WireGuard's and Tailscale's zones reject all input, so a remote device reaches the LAN's hosts by address only: the router's DNS does not answer it.
- `docs/ops.md` still pushed to 192.168.1.1, the LAN's address before Orbyt's 10.0.0.1, and said nowhere what a new router needs, in order.

A second pass the same day, for the release, booted a built image and read every configuration it starts with. It found:

- qosify shapes the upload at its package's 100mbit until the rate is set, and nothing in the private repository sets it: a faster line is capped, a slower one not shaped.
- The SMB server describes itself as "Ksmbd on OpenWrt", ksmbd's default, where the image's other names are Orbyt's.
- SSH takes passwords, though config-push logs in with a key alone.

## What Changes

- **One honk template.** The image's `config.dae` is the template config-init starts the private repository with; config-init's own copy goes. The template states what honk would otherwise do unseen: a direct DNS upstream on the mainland, a bootstrap resolver that does not go through dnsmasq, private destinations direct whatever later rules say, the health check's interval; its dial mode is `domain++`, which routes a connection again by its sniffed domain. It has an empty `node` section, a `proxy` group over every node, and commented lines that split traffic for the mainland once there are nodes. honk's check takes it as it is, and the image test runs that check.
- **dnsmasq is a lifeline**: the firmware's rules send its traffic direct, as they do the DHCP clients' and the time sync's.
- **logd's buffer in memory is 1 MiB**, a default for one option, so that it also reaches upgraded routers.
- **The skeleton sets the time zone**, Asia/Taipei: a new `uci/system.uci.tmpl`, which config-push pushes as the `system` service.
- **The VPNs' devices may ask the router's DNS**: a firewall rule opens port 53 from the `wg` zone and one from the `tailscale` zone, in a batch of its own that also reaches upgraded routers.
- **The SMB server's description is Orbyt**, a default for one option beside the hostname's.
- **The skeleton sets the upload rate and SSH by key**: `uci/qosify.uci.tmpl` holds the rate, to be set to the line's, and `uci/dropbear.uci.tmpl` turns SSH's password logins off.
- **The documents and comments follow**: `docs/ops.md` (a new router's steps, the template, the lifelines, the skeleton's new templates, 10.0.0.1, the native API's zones), `docs/services.md` (the VPNs' DNS, the daily jobs' time), the datapath seed's comment, WireGuard's peer in `network.uci.tmpl`, the fields of `secrets.yaml`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network/transparent-proxy`: dnsmasq among the router's lifelines; the image's template passes honk's check.
- `storage/data-disk`: the log daemon keeps 1 MiB of the logs in memory, whatever their size limit.
- `services/vpn`: the router answers a WireGuard peer's DNS queries at its tunnel address, and a tailnet device's at its LAN address.
- `firmware/base-system`: the SMB server's description is Orbyt on a fresh configuration.

## Impact

- `feed/net/honk`: `files/config.dae`, the init's lifeline rule, `PKG_RELEASE`.
- `files/etc/uci-defaults/89-orbyt-name` (was `89-orbyt-hostname`), `97-orbyt-log-buffer`, `98-orbyt-vpn-dns` and `files/lib/upgrade/keep.d/orbyt-vpn-dns`.
- `scripts/config-init.sh` and `scripts/config-init.d/` (`honk/` goes; `uci/system.uci.tmpl`, `qosify.uci.tmpl` and `dropbear.uci.tmpl` come; comments).
- Tests: `tests/orbyt_tests/services/datapath.py`, `config.py`; `tests/network/test_transparent_proxy.py`, `tests/firmware/test_base_system.py`, `tests/storage/test_data_disk.py`, `tests/services/test_vpn.py`, `tests/ops/test_config_push.py`, `tests/release/conftest.py`.
- `docs/ops.md`, `docs/services.md`, `docs/conventions.md`, `config/datapath.seed`.
- A router upgraded to an image with the change gets the buffer's default, the SMB server's description (while it is ksmbd's) and the DNS rules at its first boot. Its private repository keeps its own honk configuration, and gets no time zone, upload rate or key-only SSH until the administrator adds the templates.
