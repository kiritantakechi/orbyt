# Design

## Context

- `config/profiles` names each profile's seeds; seeds after a `|` apply to a board's configuration only, so the toolchain is built without them and its key (`scripts/toolchain-key.sh`) hashes the options of the seeds before it. `ubsan` was `dev` with `ubsan` after the bar.
- `build.yml` builds the `ci` profile, named in each step. Its host stage restores the toolchain from the actions cache, else from the registry, where main's runs publish it, attested (toolchain-registry). Each firmware job restores and, within the quota's room, saves one compiler cache per board, keyed by the board and the run; the `caches` job keeps the newest of each stage on main and deletes the rest (`scripts/cache-prune.sh`).
- A ubsan build compiles every C object anew (its flags differ), but Go's and Rust's caches, and the downloads, are the ci build's.

## Decisions

### D1. The ubsan profile on ci, built every week

`ubsan: … ci | ubsan`: the image CI tests and ships, instrumented. Its board-neutral seeds are ci's, so its toolchain key is ci's and a ubsan run restores main's toolchain like any run of main. `build.yml` gains a `schedule` (Saturday 18:00 UTC, Sunday 02:00 in Taipei, when no one waits for a build) and a `profile` input to `workflow_dispatch` (`ci` or `ubsan`). The workflow's `env.ORBYT_PROFILE` is `ubsan` for the schedule, the input for a dispatched run, else `ci`; every step that names a profile names `$ORBYT_PROFILE`. The workflow's variables reach every step, OpenWrt's make among them, whose `include/target.mk` takes `PROFILE` from the environment (`PROFILE?=`): named so, the variable chose a device profile `ci` and the build made no image, so the workflow's own variables are the project's by name (`ORBYT_`). The host stage outputs it for the jobs whose conditions cannot read `env`.

The run is the build workflow's, not a workflow of its own: a reusable workflow's caller must grant every permission its jobs ask for, the registry's and the signing's included, even when the jobs are skipped.

### D2. Nothing kept from a ubsan run

- **No compiler cache saved**: its objects are instrumented, of no use to a ci build, and the prune keeps a stage's newest cache, which would then be the ubsan run's. The firmware job's room step, which both saves depend on, runs for ci alone.
- **No cache pruned**: the `caches` job runs for ci alone.
- **No image audit**: the audit checks what ships, and a ubsan image holds the probe, which no shipped image may.
- **Nothing signed, drilled or published**: `sign` runs for ci alone, and the drill and the release follow it.
- **A group of its own**: the concurrency group names the profile, so the weekly run neither cancels nor is cancelled by a push to main.

A trap fails the system test it happens in (quality/undefined-behavior), and the run with it. GitHub reports a failed scheduled run to whoever last changed the schedule.

## Risks / Trade-offs

- The firmware job compiles every C object without a compiler cache: a cold ci build took up to 241 minutes of the job's 330, and instrumented code takes longer. The first runs tell; past the limit, the ubsan run gets a compiler cache of its own under a stage name that the prune keeps apart.
- System tests under UBSan run slower; a suite near its 150-minute limit may need splitting for this profile.
- On ci the profile builds what the dev one did not, every kmod and the packages they bring, and so meets copies of libtool that the last ubsan builds never met. Patch 0021 of the openwrt series stops a package whose libtool drops the sanitizer options and that autoreconf does not regenerate. The first dispatched run stopped at db (Berkeley DB), whose build system is in `dist/`: packages patch 0047 gives that copy the build's change, as openwrt 0056 does binutils'. The second stopped at db's three other copies, for SQL interfaces its build leaves out, so 0021 now checks the libtools a package's configure made, after it, rather than every copy the source carries. The hook is in `include/`, which the toolchain key hashes: this branch's runs and main's first after it build the toolchain cold.
