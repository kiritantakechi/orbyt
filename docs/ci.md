# CI

All CI workflows run on GitHub-hosted `ubuntu-26.04` x86_64 runners (4 vCPUs, 6-hour maximum job timeout).

| Workflow | Trigger | Purpose |
|---|---|---|
| `check.yml` | Every pull request and every push to `main` (including documentation-only commits) | Runs `just check` (all 24 static checks, including `spec-coverage`) followed by `just unit-test` (Rust crate tests and build-independent Python unit tests) |
| `build.yml` | Pull requests and pushes to `main` or `bump/*` touching code or test-read docs | Executes the full multi-board build, emulation test, signing, upgrade-drill, and release publication pipeline |
| `ubsan.yml` | Saturdays at 18:00 UTC and `workflow_dispatch` | Builds `main` with the `ubsan` profile and runs every system-test suite in reverse test order ([undefined-behavior.md](undefined-behavior.md)) |
| `audit.yml` | Mondays at 04:41 UTC and `workflow_dispatch` | Runs `just github-audit` to verify `release-signing` environment reviewers/branches, `main` branch protection, `r*` tag rulesets, release immutability, and `BUMP_PUSH_TOKEN` presence |
| `bump.yml` | Mondays at 03:23 UTC and `workflow_dispatch` | Runs `just upstream-bump` and `just pin-audit` ([upstream-lock.md](upstream-lock.md)), then pushes `bump/<date>` and opens a pull request via `just bump-open` whenever upstream moved ([release-flow.md](release-flow.md)) |

Three reusable workflow definitions encapsulate the shared stages invoked by both `build.yml` and `ubsan.yml`: `host.yml`, `firmware.yml`, and `system-test.yml`.

Branch protection on `main` requires `check` and `upgrade-drill`.

## Build pipeline architecture

```
supersede

host ──► firmware ──► system-test ──► sign ──► drill ──► upgrade-drill ──► publish
  │          │
  │          └─► caches
  └─► toolchain-publish
```

Pull-request runs stop after `system-test` and report `upgrade-drill` from the unsigned test results; `sign`, `drill`, and `publish` execute only on `main` and `bump/*` once repository variable `RELEASE_SIGNING` is set to `enabled`.

| Job | Responsibility |
|---|---|
| `supersede` | On `main` and `bump/*`, cancels older in-progress or approval-waiting runs on the same branch while allowing any active `publish` job to complete (`just runs-cancel`) |
| `host` (`host.yml`) | Runs three shared host jobs once for all boards: `plan` enumerates boards (`just boards`) and suites (`just suites`); `emulator` builds or restores patched QEMU, Pebble, and test signing tools; `toolchain` restores or compiles the board-neutral cross, Rust, and Go toolchains (`just toolchain-build`, [ci-caches.md](ci-caches.md)) |
| `toolchain-publish` | On `main` pushes, attests any newly built toolchain archive and pushes it to GHCR (`packages: write`; performs zero compilation) |
| `firmware` (`firmware.yml`) | Per board: compiles target packages atop the restored host toolchain (failing if any toolchain stage recompiles), runs `just image-audit`, executes `build_tree`-marked tests, and uploads unsigned artifacts with `manifest.json` (on failure, prints the last 50 lines of failed package logs and uploads full build logs) |
| `caches` | Prunes superseded ref caches after `firmware` completes, and on `main` deletes caches belonging to merged or deleted branches and closed pull requests (`just cache-prune`) |
| `system-test` (`system-test.yml`) | Per board × suite matrix: boots the unsigned board image in QEMU and executes the suite |
| `sign` | Awaits maintainer approval on `release-signing`, checks out `main`'s tooling, and signs all boards' verified artifacts via `nix run .#sign-tools -- scripts/release-sign.sh`, stamping each manifest with channel (`stable` or `candidate`) and workflow run sequence |
| `drill` (`system-test.yml`) | Per board: runs the `drill` upgrade suite from the latest stable release to the newly signed candidate using production release trust anchors |
| `upgrade-drill` | Evaluates the required merge gate via `just drill-check`: passes when all `system-test` jobs and all executed signed `drill` jobs succeed |
| `publish` | Assembles all boards' signed builds (`just release-assemble`), attests every asset in `SHA256SUMS` with `actions/attest`, and publishes an immutable pre-release (`bump/*`) or stable Release (`main`) via `just release-publish` if the built commit remains current |

On `bump/*` branches, the branch push triggers the authoritative signing-capable `build.yml` run; the companion `pull_request` event skips compilation and emits `upgrade-drill of the branch` for informational linking.

`build.yml` triggers on code changes and on edits to documentation files parsed directly by tests (`docs/patches.md`, `docs/services.md`, `docs/supply-chain/orbyt-daemons.md`), verified automatically by `tests/build/ci/test_workflows.py`. Re-running an older superseded workflow neither cancels newer runs nor prunes caches or publishes releases. Documentation-only commits on `main` do not trigger `build.yml` and leave the prior build commit eligible to finish publishing.

`ubsan.yml` invokes `host`, `firmware`, and `system-test` with the `ubsan` profile and stops there: it saves no compiler caches, prunes no caches, signs nothing, and emits no required status check names. To catch order-dependent test coupling, `ubsan.yml` executes tests within each module in reverse order (`--reversed`), complementing `build.yml`'s forward execution.

## System-test suites

`tests/suites.toml` partitions system tests into parallel suites, declaring each suite's test modules, active proxy backend (`sing-box` or `honk`), and whether it requires the latest stable release as a drill base. CI dynamically expands the matrix from `just suites` and runs `just suite <board> <profile> <suite>`, while `tests/build/ci/test_suites.py` verifies that every test module belongs to exactly one suite per applicable proxy backend.

- **A/B slots and upgrades:** `ab-upgrade`, `ab-slots` (including health-check verification), `boot-rollback`, and `drill` (end-to-end upgrade from the latest stable release plus factory-reset equivalence check).
- **System and web UI:** `system` (build outputs, kernel/toolchain properties, harness, and code standards) and `web` (Playwright Chromium tests across LuCI views and Corona).
- **Networking and transparent proxy:** `network` (WAN, NAT, port mapping, QoS), plus paired `sing-box-{datapath,engine,services}` and `honk-{datapath,engine,services}` suites exercising both proxy backends symmetrically.
- **Data-disk services:** `services` (VPNs, DDNS, ACME, Cloudflare Tunnel, terminal, metrics, traffic accounting), `containers` (Podman and `ksmbd` SMB sharing), and `storage` (Btrfs data disk and snapshots).
- **Operations and release pipeline:** `config-push`, `config-push-failure`, `sync` (`orbyt-sync` on device), and `release` (signing, provenance, publishing, and upstream bump mechanics).

Each `system-test` job downloads its board's unsigned artifacts, imports the `host` stage's cached QEMU/Pebble store paths, logs `just env-report`, and uploads its JUnit XML report (`tests/.reports/emulation.xml`); on failure or timeout, full serial console and QEMU logs are uploaded as artifacts. Suite sizing targets under 60 minutes on average GitHub runners so slower hardware allocations (up to 1.8× slower) finish comfortably inside the 150-minute job timeout.

## Shared composite actions

Reusable job setup steps live in `.github/actions/`:

- `nix`: runs `scripts/runner-prepare.sh` when requested and installs Nix via a commit-pinned `cachix/install-nix-action` that verifies a known Nix installer SHA-256 digest before execution.
- `toolchain`: restores the board-neutral toolchain archive from GitHub Actions cache or attested GHCR storage.
- `build-caches`: restores and saves per-stage `dl/` and compiler caches.
- `emulator`: imports the run's prebuilt QEMU, Pebble, and signing tools into `/nix/store`.
- `uv-cache`: caches the locked free-threaded Python test environment keyed by `tests/uv.lock`.

Compilation jobs enter `.#build`, emulation jobs enter the default `.#default` shell, and lightweight check/release jobs enter `.#quality`.

## Supply-chain and credential isolation

Every external GitHub Action is pinned to a full 40-character commit SHA with a `# vX.Y.Z` version comment, enforced by `tests/build/ci/test_workflows.py`. Dependabot (`.github/dependabot.yml`) groups weekly updates for workflow actions, `flake.lock`, `tests/uv.lock`, and `crates/Cargo.lock` with a minimum seven-day release age cooldown, while `upstream.lock` moves exclusively via `bump.yml`.

All `actions/checkout` steps set `persist-credentials: false` so `GITHUB_TOKEN` never lingers in `.git/config` where build scripts or tests could read it. Both `sign` and `publish` check out `main`'s trusted tooling rather than the target branch. Across all workflows, only two steps receive secrets: `sign` in `build.yml` (`RELEASE_APK_KEY` and `RELEASE_FW_KEY` gated by `release-signing` approval) and the branch-push step in `bump.yml` (`BUMP_PUSH_TOKEN`). Every other job runs cleanly with zero secrets in unprivileged forks.

## Validation

Every scenario in `openspec/specs/` maps either to a single `@spec` test or to an entry in `tests/verified-elsewhere.toml`, verified on every push by `just check spec-coverage`. Hardware-specific artifacts that QEMU's `virt` machine does not execute directly—SoC early loaders, board-specific U-Boot FITs, DTBs, and physical NIC driver registrations—are verified statically against the built factory image.

To run the signed upgrade drill locally against a signed artifact directory:

```sh
ORBYT_SIGNED=<signed-dir> nix develop -c just suite <board> ci drill
```

## Build time

Every host and target build (`scripts/toolchain-build.sh`, `scripts/build.sh`) enables OpenWrt's `BUILD_TIME_LOG` (recording `host-*` stages separately via openwrt patch 0004) into `logs/build-time-<build>.tsv` and prints the top 15 stages via `scripts/build-time-report.pl` using two metrics:

- **wall share**: each elapsed second divided equally across concurrently executing stages, summing to total active build wall time;
- **solo time**: seconds during which a stage ran with zero concurrency, identifying serial critical-path bottlenecks.

## Typical job durations

Runner CPU allocations vary by up to 1.8× across GitHub-hosted hardware generations; representative wall-clock ranges across both boards are:

| Job | Minutes |
|---|---|
| `host` (toolchain restored from cache or GHCR) | 3–4 |
| `host` (toolchain compiled from source) | 53–66 |
| `firmware` (warm vs cold compiler cache / kernel rebuild) | 56–187 |
| `system-test` (`drill` suite) | 63–94 |
| `system-test` (all other suites) | 16–81 |

Build jobs carry a 330-minute timeout and system-test jobs 150 minutes. End-to-end pipeline wall time averages ~3.5 hours when restoring a cached toolchain (~4.5 hours on cold compiler caches) and 4.5–6 hours when rebuilding the toolchain.
