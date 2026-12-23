# Design

## Context

The repository was written over three months by one change after another, each of which put its code where the last one's was. Two rounds of cleanup took out what served earlier builds and what was written twice. The files that grew by accretion stayed: each part of them is sound, and the whole no longer has a subject. Nothing is released and no router runs a build yet, so any structure may change; the specifications hold the behavior.

## Goals / Non-Goals

**Goals:**
- One subject for each file, in its name and its first line.
- Parts that do the same work laid out the same way: the stages of CI, the suites, the proxy's backends, the discovery protocols, the services a push writes.
- The same behavior on the router, shown by comparing old results with new ones where they can be compared.

**Non-Goals:**
- A limit on a file's length. A long file with one subject stays: `ab.uc`, `page.js`, `ubus/message.rs`, `session.rs` and the A/B tests were read and are one thing each.
- Patches to other projects' sources, which keep their upstream's form.
- The names of the checks main's rules require, `check` and `upgrade-drill`.

## Decisions

### D1. The build's stages are workflows

`host.yml`, `firmware.yml` and `system-test.yml` are workflows that others call, each with its inputs and outputs declared, and `build.yml` is what its header always drew: which stage follows which, and what signs, drills and publishes. A stage takes the profile, the boards and the caches' keys as inputs, so it reads nothing of the run that called it. The drill of the signed candidates is `system-test.yml` once more with one suite and `signed`, where it was a copy of the job.

The host stage's one job is three: `plan` lists the boards and the suites, `emulator` builds or finds the tests' emulator, `toolchain` builds or finds the toolchain. The three share nothing, so they run at the same time. What two jobs do alike are actions: `toolchain` finds the toolchain in the cache or the registry, `build-caches` restores and saves a stage's compiler and download caches.

A called workflow's jobs report as `<caller's job> / <name>`. The checks main's rules require, `check` and `upgrade-drill`, are jobs of the calling workflows and keep their names.

Actions alone, without called workflows, would have kept one file with every job's runner, permissions and matrix, which was most of its length.

### D2. The UBSan run is its own workflow

The weekly run was `build.yml` on a schedule, with the profile worked out in three places and a condition on every job that must not run. `ubsan.yml` calls the three stages with the profile `ubsan` and ends there, so what such a run must not do is absent instead of switched off. It reports no `upgrade-drill`, under any name. The weekly audit of the repository's settings leaves `check.yml` for `audit.yml` for the same reason.

### D3. The suites are data

`tests/suites.toml` describes each suite: its modules, the backend it runs against, and whether it starts from the latest release. CI's matrix is the list of names (`just suites`), and `just suite <board> <profile> <suite>` runs one, so a run by hand is what CI ran. A test module says which backends it is for with its own mark, and one test holds the list to the marks: each module once for each backend it is for.

The suites are also smaller: twenty for a board where there were twelve and the drill's job, the largest split by topic. More jobs share the same work, and each prepares its runner first; a run ends with its slowest job, which is what the split shortens.

### D4. A capability's tests may be a directory

r4s-build-foundation D13 put every scenario's test in `tests/<domain>/test_<capability>.py`. A capability whose module had grown too large has a directory instead, `tests/<domain>/<capability>/test_<topic>.py`, with its own `conftest.py` for the fixtures its topics share; a capability has one or the other, and `spec-coverage` checks it. The harness follows the same idea within its layers: `datapath`, `netprobe`, `net` and `router` held several services, protocols or concerns each, which are modules now.

### D5. The push program is modules

`device.uc` had a table of services (shared-parts D5) in a file with everything the services need. `push.uc` is the program's four commands; `push.services` is the table; each kind of service has a module in `push.services.*`; and `push.shell`, `push.files`, `push.uci` and `push.daemons` are what they stand on. `config-push.sh` uploads the directory. `check.sh`, `fmt.sh` and `pin-audit.sh` are named steps, and what the first two share is the library module `quality`.

### D6. The theme and the Orbyt pages in parts

The theme's stylesheet is written as `styles/<part>.css`, a part for each kind of widget, and its package joins them in the order its `STYLES` gives, so that the browser still loads one file. The joined file's rules are the old file's. The rpcd object `luci.orbyt` is one line that merges the operations of `luci.orbyt.slots`, `releases`, `disk` and `pods`, a module for each page.

A preprocessor or CSS `@import` would have added a build tool or a request for each part.

### D7. The daemons' like parts laid out alike

- `orbyt-proxy`: `honk` and `sing_box` have the same modules, `node`, `group`, `dns` and `route`, each rendering what the model's module of that name holds; the model's checks follow the same names.
- `orbyt-discovery`: `mdns` and `wsd` each are the loop that serves the links, a `responder`, which takes each datagram and sends what is due, and the format's `read` and `write` (`dns`, `soap`). What mDNS's responder says and which names it gives up is decided in `records`, which sends nothing, so the tests ask it directly.
- `orbyt-terminal`: the server's ubus methods and its table of terminals are modules of their own.

A corpus of 83 links and a model that uses every setting render the same configurations for both backends, byte for byte, before and after.

### D8. The flake says what there is

`flake.nix` names the systems, the packages and the shells; `nix/<name>.nix` holds each list of tools and each package. Every derivation keeps its path in the store, so no host rebuilds an environment for this change.

## Risks / Trade-offs

- [A refactoring of this size hides a change of behavior] → the configurations of `orbyt-proxy`, the joined stylesheet and the flake's derivations compared before and after; a whole configuration pushed to an emulated router; its pages opened in a browser; every suite in CI on both boards.
- [More jobs than GitHub runs at once] → a pull request's run starts forty system tests, and the free plan runs twenty at a time, so the second half waits for the first; docs/ci.md records what a run takes once CI has run it.
- [A called workflow hides what it needs] → each declares its inputs, and the caller grants its permissions by name.
- [The host stage builds anew] → once on the branch and once on `main`, which publishes the archive for every later run.
