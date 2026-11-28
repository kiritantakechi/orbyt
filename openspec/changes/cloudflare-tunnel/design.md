# Design

## Context

- cloudflared 2026.10.7 is in the packages feed, a Go program. Its init script reads `/etc/config/cloudflared`, one section `config`: with `enabled` it starts one procd instance, `cloudflared tunnel --no-autoupdate <options> run`, respawned, its stderr in the system log. With a `token` it runs a remotely managed tunnel, whose hostnames and origins Cloudflare's dashboard holds, and appends `--token <token>` to the command: the token is readable in `/proc/<pid>/cmdline` by every local process for as long as the connector runs. Without one it runs a locally managed tunnel from `/etc/cloudflared/config.yml` and a certificate of the account. The script reloads on a change of the configuration and restarts when one of its `interfaces` (`wan`) comes up.
- cloudflared takes the token from `--token`, from the environment (`TUNNEL_TOKEN`), or from a file (`--token-file`, `TUNNEL_TOKEN_FILE`), in that order. It logs its settings and its `TUNNEL_` environment at start with the token's value masked. A token is the base64 of a JSON object with the account, the tunnel's id and its secret; one that does not parse ends the connector at once.
- The connector finds Cloudflare's edge by the SRV records of `_v2-origintunneld._tcp.argotunnel.com`, asked of the system's resolver (and of 1.1.1.1 over DNS-over-TLS when that fails), and dials the addresses and port they name: QUIC first under the default `protocol` `auto` (UDP, TLS server name `quic.cftunnel.com`), HTTP/2 over TCP as the fallback (`h2.cftunnel.com`). Before its first dial it runs connectivity checks and logs their table; it holds four connections where the edge has the addresses for them, and dials again with a backoff of up to 32 s while the edge does not answer (task 2.4). Everything after the handshake, the tunnel's registration with the token's secret and the requests Cloudflare then sends through it, is Cloudflare's own protocol.
- A connector that cannot resolve the edge's names ends, about half a minute after its start, and leaves its restart to the service manager: its own systemd unit restarts it after every failure, five seconds later. The init script asks procd to respawn it with procd's defaults, which give up on an instance that ended six times within an hour of each start: after some three and a half minutes without the names, the connector stays down until the WAN comes up anew or the configuration is reloaded (task 2.5).
- The package's configuration is off, with no token, and names a log file, `/var/log/cloudflared.log`. cloudflared appends to a `logfile` as JSON lines, mode 0644, with no rotation (only its `log-directory` rotates); `/var/log` is in memory. luci-app-cloudflared's log page reads that file whole through rpcd's file read at each poll and parses each line.
- luci-app-cloudflared has three pages under VPN: the configuration, the tunnels of a locally managed account (`cloudflared tunnel list`, which needs the account's certificate), and the log. LuCI's base has a view for a service's lines of the system log, `tools.views.LogreadBox`, which luci-app-acme's log page is.
- The config push writes a uci configuration from `uci/<config>.uci.tmpl` in the private repository, `@path@` filled from the encrypted secrets, and reloads; it judges a respawned daemon after the reload. The private repository holds Cloudflare's API token as `cloudflare.api_token` (dynamic-dns, acme-certificates).
- The emulated internet's names come from the ISP's resolver, a dnsmasq that answers its own records and refuses every other name; nothing in the sandbox answers at 1.1.1.1. Its daemons run in the inet namespace (`orbyt_tests.sandbox.net`), each stand-in keeping a store the tests read (`orbyt_tests.sandbox.cloudflare`).
- CI runs once, on the final head of a stack, as its release verification; a change is verified locally until then (2026-11-19).

## Goals / Non-Goals

**Goals:**
- The connector in the image, off until a tunnel is configured, started and restarted by its configuration and the WAN alone.
- The tunnel's token readable by root alone and absent from every command line and log.
- Nothing of the connector's growing without bound in the router's memory.

**Non-Goals:**
- A stand-in for Cloudflare's edge that registers a tunnel and sends requests through it. The edge's side of the protocol is Cloudflare's alone, known here only from the connector's source; a stand-in written from that would test itself. The tests end where the router's part ends, at the dial; that a hostname of the tunnel reaches its origin is seen with the maintainer's account (`docs/services.md` says how).
- Locally managed tunnels (`config.yml`, the account's certificate), and a list of the tunnel's connections in LuCI: the page of an account's tunnels needs that certificate (D10). The package still runs a locally managed tunnel when no token is set.
- Hostnames, origins and Access policies: they are the dashboard's, not the router's.
- WARP routing of private networks through the tunnel, and the connector's ICMP proxy.
- The connector under a user of its own: the package runs it as root, as it runs Tailscale's.

## Decisions

### D1. The packages

`config/services.seed` selects `cloudflared` and `luci-app-cloudflared`; LuCI's language setting brings the page's Simplified Chinese strings. The program is Go, built with the feed's Go as Tailscale's and the containers' are; the root filesystem's partition has room for it (task 2.1 records its size).

### D2. No tunnel until configured

The package's configuration is off and holds no token, so the image needs no default of its own: the init script starts nothing while `enabled` is 0, and nothing else of the package asks Cloudflare for anything. A test shows it on a fresh boot, at the stand-in for the edge.

### D3. The token in the connector's environment (init script patch)

The init script gives the token to the instance as `TUNNEL_TOKEN` in its environment (`procd_set_param env`) in place of `--token` on its command line. A process's environment is its owner's alone to read, root's here; procd holds it as it holds the command. cloudflared reads the variable as it reads the flag and masks it in its log of the environment. procd compares an instance's environment with its command when the configuration is reloaded, so a changed token replaces the instance as a changed command does (task 2.2 shows it before the test relies on it).

*Alternative: `--token-file`.* The token lives in the uci configuration, which LuCI's page edits; a file for the flag would be a second copy to write at each start and to keep in step. The environment needs none.

### D4. The files that hold the token

`/etc/config/cloudflared` is installed 0600 (`INSTALL_CONF`) and a uci commit keeps a file's mode (dynamic-dns 2.3). Task 2.2 lists the files that hold the token on a running router and their modes; one that others read gets its own decision.

### D5. The log in the system log alone (package patch, LuCI patch)

The package's default `logfile` is a file in memory that the connector appends to for as long as the router runs, some hundred bytes for each failed dial while the edge is out of reach, and that LuCI's page can no longer show once it is larger than rpcd reads (task 2.3 measures both). The connector's stderr already goes to the system log, which is a ring of fixed size. So:

- the package's configuration no longer names a log file (a patch to `cloudflared.config`; the option stays for who wants a file);
- LuCI's log page shows the connector's lines of the system log with `views.LogreadBox`, as luci-app-acme's does, and its ACL reads the log in place of the file (a patch to luci-app-cloudflared).

If 2.3 shows the file bounded or the page reading it at any size, the two patches go and this decision records why.

*Alternative: a default in `files/etc/uci-defaults`.* No router has the package's configuration before this image, so the package's own default is the one place to state it, and upstream's users have the same file.

### D6. The connector started for as long as the tunnel is on (init script patch)

The init script asks procd to respawn the instance without a limit (`respawn 3600 5 0`): the connector ends by design when it cannot find the edge, and the tunnel is how the router is reached from outside, so an outage of the resolver or the upstream must not leave it down once it is over. A connector that ends at once, on a token that does not parse, is then started every five seconds; its line in the system log says why, and the push judges it (D7).

*Alternative: a restart from a hotplug or a watchdog.* procd already watches the instance; the limit is the one thing between it and the right behavior.

### D7. The tunnel in the skeleton, off

`scripts/config-init.d` gains the secret `cloudflare.tunnel_token` and `uci/cloudflared.uci.tmpl`: the section's `enabled` 0 and its `token` from the secret. The operator makes the tunnel in Cloudflare's dashboard, stores its token with sops, and sets `enabled` to 1. A push reloads the configuration, the init script's trigger starts or replaces the connector, and the push judges the respawned instance: a token that does not parse ends the connector at each start, and the push fails on it.

### D8. Cloudflare's edge in the sandbox, as far as a dial

- The ISP's resolver answers `_v2-origintunneld._tcp.argotunnel.com` with two SRV records, as Cloudflare's DNS does, for two names of the stand-in's addresses on the emulated internet, port 7844.
- `orbyt_tests.sandbox.cloudflare_edge`, a daemon of the inet namespace, listens on those addresses for UDP and TCP at that port and records each contact in its store: the peer's address, the transport, and what the first packet shows of the protocol (a QUIC Initial's version, a TLS ClientHello's server name). It answers nothing: the connector's dial ends in its own timeout, and it dials again.
- The tests read the store as they read the API stand-in's requests.
- The router's dnsmasq holds back answers in the documentation ranges the sandbox's addresses are from (its rebind protection); the suite's fixture that lets the emulated internet's domains through lets the edge's through with them.

### D9. Tests and their evidence

`tests/services/test_cloudflare_tunnel.py`, on the online router of the services suite:

| Scenario | Evidence |
| --- | --- |
| A fresh install | before anything is configured: `enabled` 0, no token, no instance, the stand-in's store empty |
| Dialed once configured | the token and `enabled` written as the push's template writes them, `reload_config`: the instance runs, the store holds a contact from the WAN's address, and the WAN probe's ports are refused as before |
| Dialed again after a redial | a redial with another address: a contact from the new address |
| Dialed after its names could not be resolved | the router's dnsmasq told to answer the edge's domain itself, with nothing: the instance respawned more often than procd's default allows, then the domain forwarded again: a contact, no restart between |
| Readable by root alone | `grep -rl` of the token under `/etc`: each file 0600 and root's |
| No process's arguments | every `/proc/<pid>/cmdline`: none holds the token; the instance's `/proc/<pid>/environ` does |
| Not in the logs | `loglevel` debug, a restart: neither `logread` nor a file under `/var/log` holds the token |
| A new token | another token, `reload_config`: another process id, the new token in its environment |
| Logged to the system log | `logread -e cloudflared` has the connector's lines; no `cloudflared*` under `/var/log` |
| The page and its log | LuCI's menu entry and the three views in the image; the ACL reads the log; `ubus call log read` gives the connector's lines |
| Disabled again | `enabled` 0, `reload_config`: no instance (last, the module's teardown state) |

The token's secrecy and the new token's restart fail on the image without D3's patch (the token on the command line; shown in 2.2), the log's scenarios without D5's, the outage's without D6's (2.5).

`tests/ops/test_config_push.py`: the repository the push test fills in holds the tunnel's token and its template, on; "Secrets on the device" finds the token on no sampled command line while the connector runs.

### D10. The tunnels page says why it lists none (LuCI patch)

LuCI's tunnels page runs `cloudflared tunnel list`, which needs the account's certificate, and throws when it fails: with a tunnel run on a token it opened LuCI's error dialog with the command's raw output over a view that never finished loading (seen in a browser on the emulated R4S, task 3.4). The image's tunnel is always such a one, so the page renders a failed listing instead: the pointer to the dashboard, in the string the configuration page has and its translations, and the command's error below.

*Alternative: hide the page.* The package still runs a locally managed tunnel for who configures one, and the page is that tunnel's.

## Risks / Trade-offs

- [The tunnel itself is not shown by a test] → the router's part is: the connector configured, started, dialing the edge its DNS names, restarted by a redial and a new token, its token kept. `docs/services.md` gives the check with a real tunnel (the dashboard's connector status, a hostname's request).
- [A Go program of tens of megabytes] → the image's download grows by about its compressed size; the root partition has a gigabyte.
- [The token is in procd's state] → as every instance's command and environment is; `ubus call service list` is root's, and LuCI's ACL for the page already reads the token from uci.
- [Upstream's users lose the log file by default] → the option stays; the system log holds the same lines.
