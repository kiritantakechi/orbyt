# CI

All of CI runs on GitHub-hosted ubuntu-26.04 runners (4-core x86_64, 6 hours at most per job).

| Workflow | Runs | What it does |
|---|---|---|
| `check.yml` | On every pull request and every push to main, documentation included | `just check`, whose `spec-coverage` requires every scenario of the archived specs to have its test, then `just unit-test`, the unit tests that need no build |
| `build.yml` | On every pull request and every push to main or `bump/*` that changes code | Builds and tests every board's firmware, then signs, drills and publishes a release: the pipeline below |
| `ubsan.yml` | Saturday at 18:00 UTC, and on demand | Builds main with the `ubsan` profile and runs every suite on it ([undefined-behavior.md](undefined-behavior.md)) |
| `audit.yml` | Monday at 04:41 UTC, and on demand | `just github-audit` reads back the settings the release pipeline relies on: the `release-signing` environment's reviewers, whom no administrator bypasses, and its branches, the checks and rules of main, the release tags' ruleset, and whether the bump's secret exists, which only the maintainer's token can read |
| `bump.yml` | Weekly, and on demand | `just upstream-bump` moves the sources of `upstream.lock`, and `just pin-audit` compares the other pins with upstream's ([upstream-lock.md](upstream-lock.md)); when upstream moved, `just bump-open` pushes `bump/<date>` and opens its pull request ([release-flow.md](release-flow.md)) |

Three more are the large stages `build.yml` and `ubsan.yml` share, and run only when one of them calls them (clear-structure D1): `host.yml`, `firmware.yml` and `system-test.yml`.

main's ruleset requires two checks, `check` and `upgrade-drill`.

## The build's pipeline

```
supersede

host ──► firmware ──► system-test ──► sign ──► drill ──► upgrade-drill ──► publish
  │          │
  │          └─► caches
  └─► toolchain-publish
```

A pull request's run ends at `system-test` and reports `upgrade-drill`; what comes after signing runs on main and `bump/*` alone, once the repository variable `RELEASE_SIGNING` is `enabled`.

| Job | What it does |
|---|---|
| `supersede` | On main and `bump/*`, cancels the branch's older runs that are still going or wait for an approval, but for one that is publishing (`just runs-cancel`) |
| `host` (`host.yml`) | What every board's jobs share, in three jobs. `plan` lists the boards (`just boards`) and the suites (`just suites`). `emulator` builds the patched QEMU and Pebble and the tests' signing tools when no cache holds them, and hands them to the run's jobs. `toolchain` builds the host tools and every board-neutral toolchain, the cross toolchain, Rust's and Go's (`just toolchain-build`), when neither the cache nor the registry holds them ([ci-caches.md](ci-caches.md)) |
| `toolchain-publish` | On main, attests a toolchain the registry lacks and publishes it. The one job that may write to the registry; it builds nothing |
| `firmware` (`firmware.yml`) | Per board: builds the board's target code on the host stage's toolchain, failing if it compiled any part of one; audits the image's packages against what the datapath and the services leave in and out (`just image-audit`); runs the tests that read the build tree, which only this job has. It hands on the board's unsigned artifacts and the `manifest.json` that lists them; a failed build ends with the last 50 lines of each failed package's log and uploads every log |
| `caches` | After the firmware jobs, prunes the ref's caches, and on main those of merged or deleted branches (`just cache-prune`) |
| `system-test` (`system-test.yml`) | Per board and suite: runs the suite in an emulator of its own (below) |
| `sign` | Waits for the maintainer's approval of the `release-signing` environment, then signs every board's artifacts with the pinned signing tools (`nix run .#sign-tools -- scripts/release-sign.sh`): each as the board its artifact is named after, which its manifest must name too, and of it only the files the manifest lists; every manifest as a release of its channel, `stable` on main and `candidate` elsewhere, numbered by the run |
| `drill` (`system-test.yml`) | Per board: the `drill` suite once more, to the signed candidate, with the production trust anchors |
| `upgrade-drill` | The required check, decided by `just drill-check` from the results: it passes when every system test passed, and every signed candidate's drill, or signing did not run |
| `publish` | `just release-assemble` puts every board's signed build into one release, `actions/attest` attests the build provenance of every asset `SHA256SUMS` lists, and `just release-publish` publishes exactly those: a pre-release from a bump branch, the stable release from main, neither from the other's branch, only while the commit built is still its branch's head, and tagged on that commit and its day |

A bump branch's own run, which each push to it starts, decides its pull request. The pull request's run cannot sign, so it builds nothing, and its last job, there named `upgrade-drill of the branch`, only says which run reports the check.

`build.yml` runs for a change of code, and for one of a document that a system test reads (`docs/patches.md`, `docs/services.md`); `tests/build/ci/test_workflows.py` holds the list to the tests. A new push to a pull request cancels its older run, and a new push to main or a bump branch the branch's older runs, one that waits for its signing to be approved among them: `supersede` does it and not the workflow's `concurrency`, which would cut a publish off too. A run that publishes goes on to its end. A re-run of an older run cancels none that is newer, and then neither prunes caches nor publishes: its branch has moved past it. A branch moved by documentation alone, which starts no run, leaves its last run current.

`ubsan.yml` calls the first three stages with the `ubsan` profile and nothing after them: its builds are no release, its instrumented objects enter no cache, and none of its checks bears a name main's rules require. Its suites run each module's tests last to first, `build.yml`'s first to last: a test that needs another before it fails in one of the two (test-hygiene D4).

## The suites

`tests/suites.toml` lists the suites: the test modules of each, the backend of the proxy they run against, and whether they start from the latest stable release. The workflow takes the names from it (`just suites`), a job runs one with `just suite <board> <profile> <suite>`, and `tests/build/ci/test_suites.py` holds that every test module is in one suite for each backend it is for. A new test module joins a suite there; nothing in the workflows changes.

- **The A/B slots:** `ab-upgrade`, `ab-slots` (with the health check), `boot-rollback`, and `drill`, the upgrade from the latest stable release, after which the router is compared with a fresh install given the same configuration.
- **The system:** `system`, with the tests of the build, the harness and the code standards, and `web`, LuCI's pages in a browser.
- **The network:** `network` without the proxy; then, under each backend, `sing-box-` and `honk-datapath` (the transparent proxy and its hooks), `-engine` (the model, its page, DNS and the API) and `-services` (what the services and the data disk have to do with the proxy).
- **The services:** `services`, `containers` (Pods and file sharing) and `storage` (the data disk).
- **The configuration and the releases:** `config-push`, `config-push-failure`, `sync` (a router's sync of a release) and `release` (signing, publishing and the weekly bump).

Each job downloads its board's unsigned build, whose image also trusts the keys the tests make for the run, imports the host stage's emulator, prints the host environment (`just env-report`), and uploads its JUnit report; when a test failed or the job ran out of time, the router's console of the whole run and QEMU's log too. `just suite` is the same command on the local VM, where it runs against the build in `$ORBYT_WORKDIR/out`.

A suite takes an hour at most on a usual runner, since the slowest runners take 1.8 times as long and a job has 150 minutes. One that grows past that is split in `tests/suites.toml`.

## What the jobs share

The steps that several jobs take are actions of this repository, in `.github/actions`:

- `nix` installs Nix, and prepares a runner that builds or emulates first (`scripts/runner-prepare.sh`). It runs `cachix/install-nix-action` at a commit, which names the release of Nix and the SHA-256 of its installer and checks it, so the signing job, like every build, gets a known Nix (release-chain-hardening D1).
- `toolchain` takes the toolchain's archive from the cache, or from the registry when the cache lost it.
- `build-caches` restores a stage's downloads and compiler cache before a build, and saves them after it.
- `emulator` imports the run's QEMU, Pebble and signing tools into the Nix store.
- `uv-cache` keeps the tests' Python environment, one cache per lock.

The jobs that build enter the dev shell `.#build`, which holds the build environment alone; those that emulate enter the default one, with the test environment too; the others, `.#quality`.

## Trust

Every action from outside the repository, GitHub's own included, is named by its full commit SHA with its release as a comment (`uses: actions/checkout@<sha> # v7.0.1`), so that no one who moves a tag changes what runs; `tests/build/ci/test_workflows.py` refuses any other form. Dependabot (`.github/dependabot.yml`) proposes their updates every Monday in one pull request, for the workflows and every local action, each release at least seven days old. It proposes the flake's inputs (`flake.lock`) and the tests' packages (`tests/uv.lock`) the same way, each in a pull request of its own; `upstream.lock` moves by the weekly bump alone (weekly-locks). Every checkout sets `persist-credentials: false`, so the workflow's token is in no `.git/config` that a build script or a test could read; a step that pushes gets its token for itself. The sign and publish jobs check out main's code, whichever branch they sign (release-chain-hardening D2): a branch's scripts, flake and actions never run with the release keys or with `contents: write`.

Of all workflows only two jobs reference a secret. `sign` in `build.yml` has the release keys of the `release-signing` environment, and runs neither for a pull request nor while `RELEASE_SIGNING` is unset; every other job is also the job of a fork without secrets. `bump.yml` has `BUMP_PUSH_TOKEN`, in the one step that pushes, so that the push starts the branch's `build` and the pull request its `check`; without it, the workflow pushes nothing and fails naming it. A job's token reads, unless its table says otherwise: `supersede` cancels runs, `caches` deletes caches, `toolchain-publish` writes packages, and `publish` writes releases.

## Validation

Every scenario of the archived specs (`openspec/specs`) maps to a test, or is registered in `tests/verified-elsewhere.toml` with the build or CI job that verifies it; `spec-coverage` reports the mapping and fails on a scenario without either (`nix develop .#quality -c just check spec-coverage`). The tests run in the emulator against a build's shipped image, on the VM (`nix develop -c just test <board> <profile>`) or in the suites' jobs, and write their JUnit report to `tests/.reports/emulation.xml`. What the emulator cannot run, a board's boot ROM, its U-Boot and device tree and its physical ports, is checked statically in the shipped image instead (r4s-build-foundation D14).

The release pipeline's tests run on the host (the workflows' audits, signing, publishing, the weekly bump) and in the emulator (device sync, the config push, the upgrade drill), with release keys made for the run. The drill of a signed build starts from the board's latest stable release:

```sh
ORBYT_SIGNED=<signed build> nix develop -c just suite <board> ci drill
```

`just env-report` prints the same lines in CI (x86_64) and in the local VM (aarch64).

## Build time

Every build reports where its time went (`scripts/toolchain-build.sh`, `scripts/build.sh`). OpenWrt's build time log (`BUILD_TIME_LOG`) records when each prepare, configure, compile and install stage of each package began and ended (a host build's as host-prepare, host-configure, host-compile and host-install, patch 0042), in the tree's `logs/build-time-<build>.tsv`: `host`, or the build directories' suffix. At the end of the build, `scripts/build-time-report.pl` prints the 15 stages that took the most time, each with two figures:
- **wall share**: each second of the build is divided among the stages that run in it, so the shares add up to the time anything ran;
- **solo time**: the seconds in which the stage ran alone, the part of the build that only a faster stage would shorten.

The report is in every build's log, CI's included.

## Durations

The host stage builds every toolchain once for all boards, and each firmware job builds the board's target code alone, on a compiler cache of its own (build-acceleration D2, D6). What the jobs of the runs that passed from 2026-12-18 to 2026-12-24 took, on both boards (runs 50393021793, 50451387333, 50632912912, 50746676862, 51057206632, 51155855526 and 51573239517), and the two `host` that built their toolchain on 2026-12-24 (runs 51522127581 and 51530929183); the runners' CPUs differ, and one takes up to 1.8 times as long as another:

| Job | Minutes |
|---|---|
| `host`, its toolchain restored | 3 to 4 |
| `host`, its toolchain built, as every change to the key's inputs asks | 53 to 66 |
| `firmware`, the longer on a new toolchain (a new compiler to ccache) or kernel configuration | 56 to 187 |
| `system-test`, `drill` | 63 to 94 |
| `system-test`, each other suite (run 51573239517) | 16 to 81 |

A build job may take 330 minutes and a system test 150. From its start to its last test, a run takes about 3.5 hours with the toolchains restored (4.5 on empty compiler caches), and 4.5 to 6 hours when it builds them.
