# Tasks

## 1. The router answers for its services (design D1)

- [x] 1.1 `Router.instances`, `Router.pids` and `Router.log`; the terminal's, the accounting's, the mapping's, the tunnel's and dynamic DNS's modules and the containers' test on them, their own parses gone.

  Verify: `just check`; `tests/unit/test_router.py` passes on a router that answers with procd's output for a running instance, one that ended and a service procd does not know.

## 2. One batch of settings (D2)

- [x] 2.1 `Router.uci`; `services.config.batch` and `skeleton`; `ddns.batch`, `certs.batch` and `tunnel.batch` on them, `ddns.commit`, `certs.apply` and `tunnel.commit` gone; the WireGuard peer's and the exposed port's batches through `Router.uci`.

  Verify: `just check`; `tests/unit/test_push_templates.py` holds each service's batch to its template, named and switched on, with the secret in its placeholder's place. Seen 2026-11-30: each of the three batches is, line for line, the one the code before this change made for the same token.

- [x] 2.2 From the pull request's review: `Router.uci` fails on a batch uci says anything of and reverts its packages, where `uci -q batch` had passed over every line uci refused in silence; `services.config.batch` drops indented comments and lines of spaces, quotes a secret for uci and fails on a placeholder with no secret, as the push does.

  Verify: `tests/unit/test_router.py` and `tests/unit/test_push_templates.py`. Seen 2026-11-30: for the three templates, and for one with an indented comment, a line of spaces and secrets with a quote and a `#`, the batch is byte for byte what the push's jq program makes of it.

## 3. Modes, arguments, scratch files (D3)

- [x] 3.1 `Router.listed` and `ROOT_ALONE`, `command_lines` and `COMMAND_LINES`, the three scratch files through `device.paths.scratch`.

  Verify: `just check`; `tests/unit/test_router.py` reads a mode, an owner and a group from a listing.

## 4. The two pages (D4)

- [x] 4.1 The deltas of services/dynamic-dns and services/certificates; the menu's entry and the catalogue asserted for dynamic DNS, the catalogue for the certificates.

  Verify: `openspec validate stack-hygiene --strict` and spec-coverage pass. Seen 2026-11-30 in the root file system of the R4S's dev image of e3fc44a: `luci-app-ddns.json` holds `admin/services/ddns`, `luci-app-acme.json` holds `admin/services/acme`, and `ddns.zh-cn.lmo` and `acme.zh-cn.lmo` are there and not empty.

## 5. The documents (D5)

- [x] 5.1 docs/conventions.md: the four batches of first-boot defaults, and what the router answers for every service's tests; `openspec/specs/.gitkeep` removed.

  Verify: `just check`; the four scripts under `files/etc/uci-defaults` that write a marker are the four the document names.

## 6. Verification

- [x] 6.1 The checks and the unit tests where this change was made, a cloud machine with no emulator.

  Verify: `just check` passes, all 16 checks. Seen 2026-11-30: of the unit suite, the tests that need neither a build tree nor network namespaces pass, the 13 new ones among them, and the others fail as they did before the change, for the tree and the namespaces the machine lacks.

## Workflow follow-up

- The services', the config push's, the device sync's and the emulation's suites run on the emulator in the build workflow's run of this change's pull request, on both boards, as its release verification; the run is recorded for this change in docs/ci.md.
- Archived with spec-strict, before that run.
