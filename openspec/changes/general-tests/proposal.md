# Proposal

## Why

On 2026-12-13 the maintainer asked how well Orbyt is tested ("我们的测试覆盖程度怎么样"), and after the assessment asked for tests that hold for a whole class rather than for one fix, and for a pass over every existing test ("不要做打补丁测试，要做通用型测试，顺便检查一下以前的全部测试，全部打磨一下。通用规范美观全面。").

Every spec scenario has its test, yet each test checks what its own change made. Nothing checks a class as a whole:

- **Upgrades.** The drill checks that the candidate boots, passes the health check and keeps the pushed values. A kept configuration that the candidate's first boot would have set differently, as the stable release of 2026-12-11 would have kept WireGuard without honk's bypass mark, passes it.
- **The drill's base.** A pull request's drill upgrades the build to itself; only main's and a bump's runs drill from the latest stable release, after the change merged or the bump was approved for signing.
- **The drill's configuration** is the skeleton's: the web interface on its own ports, DNS through honk alone and the firewall's own rules, as a router in use has them, never go through the drill.
- **Services.** Four services are killed in their own tests. Killing every running instance of a booted router in the emulator, on 2026-12-13, found two that never come back: ksmbd's user-space server and the log written to the data disk.
- **Pages.** The pages ran in a browser in dated checks of 2026-11-23 and 2026-12-02 only. Opening all 55 pages of the menu, on 2026-12-13, found four that grow wider than the window: the routing table at a desktop's width, the processes, the startup and the Cloudflare Tunnel's settings at a phone's.
- **Page operations.** The Pods' page offers `pods_apply`, which no test calls, and `pod_restart`, which a test calls only to see it refused.

## What Changes

- **An upgrade ends as a fresh install does**: after the drill's candidate is confirmed, the drill records the router's state, resets it to factory, sets it up and pushes the same configuration again, and requires the same state: every uci option, the enabled services, the running instances, the listening ports and the accounts. Values the first boot generates are named in one reviewed list.
- **Every pull request drills from the latest stable release**: the drill job runs for pull requests too, with the candidate signed by the run's own test keys, which the base trusts for the drill. The drill check requires a drill that ran to pass.
- **A configuration like the maintainer's**: the drill's configuration moves the web interface to ports of its own with HTTP sent on to HTTPS, sends DNS through honk alone, and adds the firewall's two reject rules and the traffic accounting's networks, and the drill finds each again.
- **Every service started again**: a system test kills every running instance, one at a time, and requires procd to start it again, listening on every port and offering every ubus object it had. ksmbd's server and the log's readers get procd's respawn, and the log file's reader goes and comes with the data disk. ubusd is left out, with the reason: the daemons connect to the bus once.
- **Every page of the menu in a browser**: a system test opens every page of LuCI's menu in Chromium, driven by Playwright, at a desktop's width in light and at a phone's in dark: no script error, the view drawn, nothing wider than the window. The theme's table cells break a long token where they must, a table's heads wrap between their words, a row's buttons wrap, and a value field's button wraps its value.
- **Every operation of the pages tested**: a check requires every operation an app's grant names to be called by a test as the page calls it; `pods_apply` and a Pod restarted from the page get their scenarios.
- **The tests polished**: one pass over every test module and the harness, to the conventions `docs/conventions.md` states: a claim that something stays so is watched throughout with a new `model.poll.holds`, an assertion in a loop names its case, a fixture fails rather than asserts, a test's name states its claim.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release/upstream-bump`: the drill passes only when the upgraded router equals a fresh install of the candidate with the same configuration; every pull request drills from the latest stable release.
- `build/ci`: the drill check requires every drill that ran to pass.
- `firmware/base-system`: every service started again when it ends (new requirement).
- `firmware/web-theme`: every page of the menu drawn in a browser (new requirement).
- `firmware/web-pages`: every operation of the pages tested (new requirement).
- `services/containers`: a Pod restarted and the declarations played again from the page (new scenarios).
- `storage/data-disk`: the log written to the data disk again once it is back after a removal (new scenario).

## Impact

- `tests/`: the drill (`orbyt_tests/services/drill.py`, `release/conftest.py`, `release/test_upstream_bump.py`), a router-state module and a browser module in the device layer, new tests in `firmware/test_base_system.py`, `firmware/test_web_theme.py`, `firmware/test_web_pages.py`, `services/test_containers.py`, the model's candidate for a drill, `model.poll.holds`; the polish pass across the suites; Playwright in `tests/pyproject.toml` and `uv.lock`.
- `flake.nix`: Chromium in the test environment.
- `.github/workflows/build.yml` (the drill job for pull requests), `scripts/drill-check.sh`.
- `patches/packages` 0044 (ksmbd-tools), `patches/openwrt` 0064 and 0065 (ubox's log readers), each with its write-up in `docs/patches.md`; packages 0042–0043 and openwrt 0062–0063 are taken by open pull requests.
- `feed/luci/luci-theme-corona`: three rules of the stylesheet.
- `feed/utils/orbyt-data`: the first boot's fstab without block detect's mounts (`PKG_RELEASE` 6).
- `docs/ci.md`, `docs/release-flow.md`, `docs/conventions.md` (`holds` beside `until`).
- CI: code changes, so the pull request runs the full build, and its drill jobs run for the first time.
