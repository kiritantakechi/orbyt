# Proposal

## Why

On 2026-11-30 the maintainer asked for the code to be tidied and every spec to be checked. The last passes over the harness and the tooling were archived on 2026-11-23; the stack built since (dynamic-dns, acme-certificates, cloudflare-tunnel, lan-services, upnp-pcp, honk-closed-spares, dynamic-dns-ifup) added a harness module for each service, written one after the other. A review of them, and of all 39 specs against their tests, found:

- Each service's module asks procd for its instances in a parse of its own (five modules and a test parse `ubus call service list`), reads its lines of the system log with its own `logread -e … | tail`, and applies a batch of settings with its own heredoc.
- The three services a config push configures (dynamic DNS, certificates, the tunnel) each read their template under `scripts/config-init.d/uci` and fill in its placeholders with code of their own.
- Four tests read a file's mode with their own `ls -ln`, and four files hold the loop over every process's arguments.
- Three tests write to the router's `/tmp` by a path of their own, beside `device/paths.py`'s scratch directory (test-hygiene D5).
- services/dynamic-dns says its page is under Services, and no test looks at the menu. Its page and the certificates' ship their Simplified Chinese catalogues, as every page of the stack does, and neither spec says so, where the other four specs of the stack do.
- docs/conventions.md names two of the four batches of first-boot defaults.
- `openspec/specs/.gitkeep` keeps a directory that 39 specs keep.

## What Changes

- **A service's instances, once**: `Router.instances` and `Router.pids` read procd's list; the services' modules keep their names and their waits.
- **A batch of settings, once**: `Router.uci` applies and commits one; `services.config.batch` fills a push's template for a test, and the three services' `batch` functions are that with their names.
- **A file's mode, the log's lines, the processes' arguments, once**: `Router.listed` with `ROOT_ALONE`, `Router.log`, `device.arguments.command_lines`.
- **Every scratch file in the scratch directory**: the three paths through `device.paths.scratch`.
- **The two pages' menu and catalogue asserted**, and their specs saying what the other four say.
- **The conventions** naming the four batches, and what the router answers for every service's tests.
- `openspec/specs/.gitkeep` removed.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/dynamic-dns`: the page is offered in Simplified Chinese when that is the interface's language, and its scenario looks at the menu and the catalogue.
- `services/certificates`: the same for the certificates' page.

## Impact

- `tests/orbyt_tests/device` (`router.py`, `paths.py`, `arguments.py`) and `tests/orbyt_tests/services` (`config.py`, `ddns.py`, `certs.py`, `tunnel.py`, `terminal.py`, `accounting.py`, `mapping.py`, `app.py`, `vpn.py`); the tests of the services, of the config push, of the device sync and of the emulation; two new unit test modules.
- `docs/conventions.md`.
- No firmware change, and no change to what a test asserts beyond the two pages.
