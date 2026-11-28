# Proposal

## Why

The router's WAN addresses change with every PPPoE session (the ISP hands out a new IPv4 address on each dial-in), so the services it offers from outside, WireGuard first, are reachable only by an address that no name follows. The maintainer's domains are at Cloudflare; the router should keep their records on its current addresses itself. The stock way to do that, ddns-scripts with its Cloudflare provider, puts the API token on command lines, where every local process can read it (curl's for each request, and awk's and sed's for the log's every line), and a token or record changed through LuCI or a push takes effect only after a restart.

## What Changes

- **Dynamic DNS in the image**: ddns-scripts with its Cloudflare provider and LuCI's DDNS page (luci-app-ddns), for an A record from the WAN's IPv4 address and an AAAA record from its IPv6 address. The image starts with no DDNS service: the package's two example services go, on a fresh install and on an upgrade that brings the package.
- **The API token through the config push only**: a new secret, `cloudflare.api_token`, in the private repository, and a DDNS template in its skeleton, off until the operator names the records. On the router the token lives in `/etc/config/ddns`, which root alone reads.
- **The token off every command line** (two patches to ddns-scripts, meant for upstream): its functions hand awk the password in its environment where they encode it and mask it in the log, and the Cloudflare provider has curl read its request headers from a file only root reads, removed after each request, so the token appears in no process's arguments and in none of the commands ddns-scripts logs.
- **A changed configuration takes effect** (a patch to ddns-scripts' init script, meant for upstream): its instances depend on `/etc/config/ddns`, so a reload after a change restarts them, as LuCI's Save & Apply and the push both reload.
- **Records updated on a new address without waiting**: ddns-scripts' interface hotplug restarts a service when its interface comes up or its addresses change, and leaves the other services running (a patch, if the emulator shows that it does not); the registered address is read from Cloudflare's API, not from DNS, which shows Cloudflare's proxy for a proxied record.

## Capabilities

### New Capabilities
- `services/dynamic-dns`: the router's WAN addresses kept in DNS at Cloudflare: the records it updates and when, the secrecy of its API token, changes taking effect, and the service in LuCI.

### Modified Capabilities
- `ops/config-push`: "Secrets stored encrypted" adds the Cloudflare API token to the secrets the private repository holds encrypted and the push keeps off command lines.

## Impact

- `config/services.seed`: ddns-scripts, ddns-scripts-cloudflare, luci-app-ddns (its Simplified Chinese strings follow LuCI's language setting).
- `patches/packages/`: patches to ddns-scripts (the password in awk's environment; the provider's headers from a file; the init script's instances on their configuration file and kept across another's start, as the emulator shows the need), with their write-ups in `docs/patches.md`.
- `files/etc/uci-defaults/93-orbyt-ddns`: the package's example services removed while they are the package's.
- `scripts/config-init.d/`: the secret `cloudflare.api_token` and `uci/ddns.uci.tmpl`.
- Tests: `tests/services/test_dynamic_dns.py` against a stand-in for Cloudflare's API on the emulated internet (`tests/orbyt_tests/sandbox/cloudflare.py` and `cloudflare_api.py`, served as `api.cloudflare.com` with the sandbox's test CA); the config push's secrets test extended to the token, its recorder of a program's arguments moved to the harness.
- `docs/services.md` (DDNS) and `docs/ops.md` (the secret and the template).
- CI: the seed's new packages move the host-toolchain key, so the stack's release verification builds the host stage anew; the change itself is verified locally.
