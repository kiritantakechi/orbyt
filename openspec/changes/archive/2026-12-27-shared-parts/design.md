# Design

## Context

first-release-baseline took out what served builds before the first release. What is left was written over three months by one change after another, each correct for itself, so the same part exists in as many places as changes needed it. The specifications hold the behavior, and nothing is released, so any structure may change.

## Goals / Non-Goals

**Goals:**
- One place for each part that several others need, under a name the reader finds.
- Siblings that look alike: apps, backends, services, checks, link forms.
- The same behavior on the router, shown by comparing the old code's results with the new one's where that can be done.

**Non-Goals:**
- Code without a second copy: `build.yml`, the theme and the flake were read and stay.
- The apps' split by software (luci-apps D1), which the library does not touch.
- Patches to other projects' sources, which keep their upstream's form.

## Decisions

### D1. A library for the LuCI apps

`luci-app-orbyt` had a module that draws its pages, and since no app may use another (luci-apps D1), the views of `luci-app-tailscale` and `luci-app-orbyt-proxy` defined the same functions again. LuCI has a place for such parts: a package `luci-lib-<name>` beside the apps, which it uses for its own (`luci-lib-base`, `luci-lib-ip`, `luci-lib-jsonc`). `luci-lib-page` holds what the apps share and nothing else: `page.js`, with which a view draws its panels, rows, tables, buttons and dialogs, follows its state and calls its backend, and `ucode/page.uc` (D3). `luci.mk` installs them as `resources/page.js` and the ucode module `luci.page`, and builds the catalogue `luci-i18n-page-*`. An app depends on it as it depends on `luci-base`, and installing an app alone still brings all it needs.

One module copied into each app at build time would have kept the apps free of a dependency, at the price of four copies on the router and a rule of our own that no other LuCI app has.

### D2. An operation fails one way

An operation answers `{ ok: true }`, or `{ error }` with the failure's name and, where a command ran, `output`, what it said. `page.operations()` declares a backend's operations with the words for their failures, and turns such an answer, a refused call and a call without an answer into one rejection. The button or the dialog that ran the operation shows it as a notification that stays. Before, a failure had two paths, an answer that a view passed to `done()` and a rejected call that it caught, and each view took both. Now no view reads `error`, and none can forget one. What a state could not read is no failure of an operation: it has a field of its own, and the page says it in its place.

### D3. The rpcd backends' module

`luci.page` runs a command, starts one detached with its output in the system log, reads a tool's lines from that log, finds the processes of a program and makes the answers of D2. The four backends each defined them, and two found a program's processes in different ways. A backend now holds its operations and what is its software's.

### D4. The proxy's backends share their service

honk's and sing-box's init scripts did the same around different programs: render the model, make a run directory beside the running one, check it, swap it in under a lock, keep the data directory on the data disk or in RAM, restart onto and off that disk. `/lib/functions/orbyt-proxy-backend.sh`, in the `orbyt-proxy` package both depend on, does that for the backend whose init script loads it. The script says its `BACKEND` and `CONFIG` and defines four functions, and a fifth if a running backend takes more at a reload than its configuration (honk's CPU pinning). A third backend would be those lines and its own program.

### D5. config-push's services in one table

`device.uc` branched on the service's name wherever services differ: what to save, how to write, how to reload, when it is back, how to put it back. Each service is now an object with those functions, `SERVICES` lists them, and `uci_service()` makes the one for a service of uci batches alone. `apply` is one sequence that asks the object. A new service is an entry of the table.

### D6. The scripts say each thing once

- `usage` prints the arguments of the script's own `# Usage:` line, so the header is where they are written, and every script refuses a wrong command line with it.
- The build tree's questions are `tree`'s functions (`require_tree`, `require_sources`, `makefile_value`), the toolchain's record is `toolchain`'s alone, and every list of checksums is written and checked by `manifest`'s.
- `audit` keeps an audit's findings and gives its verdict, for `image-audit`, `github-audit` and `marks`, which each kept their own.
- `build.sh` is six steps, a function each, in the order they run.

The toolchain's scripts and modules are part of its cache's key, so CI builds the host stage anew for this change. That was the reason first-release-baseline left their comments on toolchains without a record; they are corrected here.

### D7. The repository's own checks as one command

`skeleton` and `forbidden-patterns` were shell and awk in `check.sh`; `modules`, `order`, `ucode` and the boards' schema were Python commands with an entry point each. They are now modules of `orbyt_tests.model.checks` with one form, `problems()`, a line for each violation, and one command, `code-check <name>`, runs them. `check.sh` lists the checks and runs the tools; `just check <name>` keeps every name.

### D8. orbyt-proxy

- A closed set of words (backends, policies, networks, log levels, schemes) implements `Word`: one table, read and written from it, and listed by the message that refuses another word.
- The model's checks are a module apart from the reading and the merging of its files, and every complaint has the form `place: problem`. A subscription's URL is parsed there, once, and is a URL from then on.
- What a name, a host, a port or a quoted text may be is `text`'s.
- honk's sections and sing-box's objects each have a builder that leaves out what has no value.
- A share link is a URI or vmess's JSON, with one reader for each form.
- An error says what failed and carries its cause.

A corpus of 83 links, of every form and with every fault the renderers know, and a model that uses every setting gave the same configurations for both backends, byte for byte, before and after.

### D9. The web UIs' pnpm

doona and sing-box-dashboard each defined pnpm's download, its environment and its installation. `feed/devel/pnpm.mk` says them once; a package names its version, its hash and its command, as the version is the one its source's `packageManager` asks for. The file sits in the feed beside the packages that include it, as the feeds' own `lang/*/*.mk` do.

## Risks / Trade-offs

- [A refactoring of this size hides a change of behavior] → old and new results compared for `orbyt-proxy` and `device.uc`; every page operated in a browser on an emulated router; every suite in CI on both boards.
- [The library is one more package for whoever takes a single app elsewhere] → it depends on `luci-base` alone.
- [The host stage builds anew] → on the branch once, whatever follows on it, and on `main`, which publishes the archive for every later run.
