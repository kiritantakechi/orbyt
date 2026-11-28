# Design

## Context

- ddns-scripts 2.8.5 (the packages feed) runs one updater per enabled `service` section of `/etc/config/ddns` under procd (`dynamic_dns_updater.sh -S <section>`, with a reload trigger on `ddns`). Its Cloudflare provider, `update_cloudflare_com_v4.sh`, is sourced by the updater and builds curl's command line as a string: with an API token (`username` set to `Bearer`), the header `Authorization: Bearer <token>` is an argument of curl, readable in `/proc/<pid>/cmdline` by every local process while the request runs.
- The updater's own functions put the password on command lines as well, for every provider: `urlencode` hands its string to awk as `-v str=...`, once for the password at each start and once for every line it logs to the service's log, the dump of the section's options with the password among them; and `write_log` masks the password in the log file with `sed -e "s/<password>/***PW***/g"`, on every line it writes. The log file is on by default.
- The provider only updates records that exist: it looks up the zone by name and the record by name and type, then patches its `content`. With `use_api_check` set it reads the address a record holds from the API, which shows the record's own address where DNS shows Cloudflare's proxy.
- The package's hotplug script starts a service on `ifup` of its interface and stops and starts it on `ifupdate` with new addresses, by `/etc/init.d/ddns start <section>`; its check interval is at least five minutes. A start that names one section leaves the other sections' updaters as they are: rc.common adds the named instance to the service (procd's `add`) and replaces nothing (seen on the emulator, task 2.2, where the proposal had feared otherwise).
- `/etc/config/ddns` is installed with mode 0600, and the package ships two example services, disabled, with placeholder credentials.
- A procd reload restarts an instance only when its definition changed; the updater's definition is its command line, which names the section alone, so a changed token or record leaves running updaters on their old configuration, which each reads once as it starts (seen on the emulator, task 2.1).
- The config push writes a uci configuration from `uci/<config>.uci.tmpl` in the private repository, `@path@` filled from the encrypted secrets, and reloads with `reload_config` unless the service needs more (`scripts/config-push.d/device.uc`). Its secrets test samples every command line on the router during a push and records the arguments of the programs that take a secret (`tests/ops/test_config_push.py`).
- The emulated internet serves its services over HTTPS with the sandbox's test CA, named by the ISP's resolver; the Releases stand-in is the pattern, a store the tests write (`orbyt_tests.sandbox.releases`) and a daemon that serves it (`orbyt_tests.sandbox.releases_api`). A redial hands the router the ISP pool's next IPv4 address; its IPv6 address comes from SLAAC on a fixed prefix and stays.
- CI runs once, on the final head of a stack, as its release verification; a change is verified locally until then (2026-11-19).

## Goals / Non-Goals

**Goals:**
- An A and an AAAA record at Cloudflare that follow the WAN's addresses, updated as the address changes.
- The API token readable by root alone and absent from every command line and log.
- Changes from LuCI or the push effective on reload.

**Non-Goals:**
- Providers other than Cloudflare, and records of hosts on the LAN. Other providers' own scripts keep the command lines they build.
- Creating records or zones: the operator creates the records once, at any address.
- The token outside uci (a file of its own, as Tailscale's key): LuCI's page edits the uci option, and the file is root's already.

## Decisions

### D1. The packages

`config/services.seed` selects `ddns-scripts`, `ddns-scripts-cloudflare` (which brings curl) and `luci-app-ddns`; LuCI's language setting brings the page's Simplified Chinese strings. The image keeps the package's defaults otherwise. ddns-scripts depends on `ip`, which iproute2's `ip-tiny` provides: from here on the image's `ip` is iproute2's, BusyBox's applet behind it (seen in the image of 2026-11-28: `/sbin/ip` links to `/usr/libexec/ip-tiny`).

### D2. Two services, off until the operator names them

The private repository's skeleton (`scripts/config-init.d`) gains the secret `cloudflare.api_token` and `uci/ddns.uci.tmpl`: a service `wan4` (A, `interface` and `ip_network` `wan`) and a service `wan6` (AAAA, `use_ipv6` 1, `interface` and `ip_network` `wan6`), each `service_name` `cloudflare.com-v4`, `username` `Bearer`, `password` `@cloudflare.api_token@`, `use_api_check` 1, `domain` a placeholder `host@example.com` with its `lookup_host` `host.example.com`, and `enabled` 0: the operator sets the two names and enables them.

The image starts with no service. A defaults script of its own, `files/etc/uci-defaults/93-orbyt-ddns`, deletes the package's two example services while they are still the package's (their placeholder user name), on a fresh install and on the first boot after an upgrade that brings the package alike: an upgraded router keeps `/etc/orbyt-services`, so the services' first-boot defaults (`92-orbyt-services`) would leave them. A service an operator made of an example stays.

Alternatives considered:
- One service per record type found by the address: ddns-scripts takes one record type per service.
- Example services kept: their placeholder credentials and a provider the image does not ship confuse the page.
- The image's own `/etc/config/ddns` without them (`files/`): the build installs files as the repository has them, readable by all, and uci keeps a file's mode when it commits, so the token would be readable by all.

### D3. The token in `/etc/config/ddns`, root's alone

The token stays a uci option, where LuCI's page and the push both write it. The package installs the file 0600, and uci's commit keeps a file's mode, whatever it is (task 2.3), so it stays root's alone; a test holds that after a push-like batch and a commit.

### D4. The password off the updater's command lines (ddns-scripts patch)

`urlencode` takes its string from awk's environment (`ENVIRON`), not from `-v`, and `write_log` masks the encoded password with the same awk, which reads it from its environment and replaces it literally, not with `sed` and the password as its pattern: an environment is root's alone to read, as the configuration is. The password of every provider's service thus stays off the command lines of the functions every service runs. The patch is in `patches/packages/`, `Upstream-Status: Pending`, written up in `docs/patches.md`.

Alternatives considered:
- The string on awk's standard input: awk reads records, and a password with a line break would be two.
- Shell pattern replacement for the mask (`${message//password/mask}`): the password is a pattern there, and one with `*` or `?` would mask what it does not hold.

### D5. curl's headers from a file (ddns-scripts patch)

The provider writes its request headers (the token's `Authorization` or the global key's `X-Auth-Email` and `X-Auth-Key`, and `Content-Type`) to `<ddns_rundir>/<section>.hdr` with umask 077 just before each request, passes `--header @<file>` (curl reads headers from a file since 7.55), and removes it after: the file exists while curl runs, root's alone, on the run directory's tmpfs. The command line the provider logs names the file. A patch of its own, as the provider is a package of its own: `patches/packages/`, `Upstream-Status: Pending`, `docs/patches.md`.

Alternatives considered:
- `--config` with a curl configuration file: the same effect with a second file format; `--header @file` is the one curl documents for headers.
- The token in curl's environment: curl takes no header from its environment.

### D6. The updaters depend on their configuration (ddns-scripts patch)

The init script sets `procd_set_param file /etc/config/ddns` on each instance, so procd compares the file's checksum at a reload and restarts the instances when it changed: a token or a record saved in LuCI or pushed takes effect, and the push's default reload needs no case of its own. Every updater restarts on any change; a restart reads the record and writes nothing when it is current (D2's `use_api_check`).

Alternatives considered:
- A restart for ddns in `device.uc`: the push alone would be fixed, not LuCI's Save & Apply.
- A checksum of the section's own options per instance (`procd_set_param data`): restarts only the changed section, at the cost of serializing the section in shell; the whole file is the idiom of the packages feed.

### D7. A stand-in for Cloudflare's API

On the emulated internet, as GitHub's Releases: `orbyt_tests.sandbox.cloudflare` is the store the tests write and read (the token it accepts, the zones and their records, the request log, the hold), under the sandbox's layout, and `orbyt_tests.sandbox.cloudflare_api` the daemon of the inet namespace that serves it as `https://api.cloudflare.com/client/v4` with a certificate of the sandbox's CA (`internet.CLOUDFLARE` among `internet.SERVERS`): zones by name, records by name and type, a record by id, and `PATCH` of a record's `content`, as the provider calls them. A request with another token gets Cloudflare's error with `"success": false`. Every request is appended to the log (method, path, the token it carried, body). A hold, while it is set, keeps each response waiting, so that a test sees a request under way.

The router resolves the name through the ISP's resolver; dnsmasq's rebind protection holds back its documentation-range address as private, so `internet_zone` lets the domains of the emulated internet's servers through, `cloudflare.com` with `example.net`. curl, built with mbedTLS, trusts the system's bundle alone, not a certificate beside it, so the tests' services name the test CA themselves (`cacert`, ddns-scripts' option).

### D8. Tests and their evidence

`tests/services/test_dynamic_dns.py`, the services suite, configures the two services with a uci batch as the push writes them, the skeleton's own template with its records named and its services on (`orbyt_tests.services.ddns.named`; the push itself is ops/config-push's test), and the test CA as their `cacert`, in a module fixture; each test leaves the services as it found them (testing/harness):
- No service until configured: a fresh router's `/etc/config/ddns` holds no service; with the package's own file put back from `/rom` and the defaults script run again, as after an upgrade that brings the package, it holds none either, and a service an operator made of an example is kept.
- Records after dialing in: both records hold the WAN's addresses (`ubus` network status), and both updaters run.
- A new address after a redial: the A record holds the new address within a minute, and the AAAA service's updater still runs.
- A record already current: a restart reads the record and sends no `PATCH`.
- Readable by root alone: `/etc/config/ddns` is root's, mode 0600, after the batch's commit.
- No process's arguments: an update runs with every run of awk and sed recording its arguments (the recorder of the push's secrets test, moved to the harness for both) and the stand-in holding its response: neither a recorded argument nor any `/proc/*/cmdline` during the hold has the token, and the held request carried it.
- Not in the logs: with the service's log at its most detailed (`use_logfile` 1, updates logged at level 7), neither `logread` nor the log file holds the token.
- A new token: the token is changed, `reload_config` run, and the next requests carry the new one.
- The services' state: `ubus call luci.ddns get_services_status` lists both services, the enabled one with its record's address.

`tests/ops/test_config_push.py`'s "Secrets on the device" pushes the same template, filled in the same way, with the stand-in's token as the repository's secret: the token is in no sampled command line, and `/etc/config/ddns` is root's alone.

## Risks / Trade-offs

- [The record does not exist at Cloudflare] → The provider logs that it found no record and the service retries; `docs/services.md` says to create the records first.
- [Cloudflare changes its API] → The stand-in follows today's v4 API; the provider is upstream's, and a bump brings its changes.
- [A patch that upstream changes under it] → The patches are small and stated in `docs/patches.md`; the series stops at a patch that does not apply, named.
- [Every updater restarts on any change of the file] → Each restart costs one API read per service.
- [The seed's packages move the toolchain key] → CI's host stage builds anew at the stack's release verification, about two to three hours.
