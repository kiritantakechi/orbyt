# Orbyt

Orbyt is an OpenWrt firmware for the FriendlyElec NanoPi R4S and R6S. It is built from pinned upstream sources and a reviewed patch series, tested by booting the shipped image in an emulator, and released signed, after each board's upgrade from the last stable release has been drilled.

The repository lives on Codeberg ([codeberg.org/kiritan/orbyt](https://codeberg.org/kiritan/orbyt)); GitHub ([github.com/kiritantakechi/orbyt](https://github.com/kiritantakechi/orbyt)) mirrors it and runs CI and releases.

## What the firmware does

- **Two system slots with rollback.** The boot disk holds slots A and B. An upgrade writes only the slot that is not running and boots it on trial; a health check confirms it, or U-Boot falls back to the other slot ([docs/ab-layout.md](docs/ab-layout.md)).
- **A datapath in eBPF.** PPPoE on the WAN with IPv6 prefix delegation; rule-based transparent proxying by honk, its direct traffic forwarded in the kernel; full-cone NAT44 by einat, with masquerade as its fallback; upload shaping with cake by qosify; software flow offloading.
- **Services on a USB data disk.** A Btrfs data disk with snapshots; Podman for app containers declared as Pods; SMB shares by the in-kernel ksmbd; WireGuard and Tailscale; dynamic DNS, ACME certificates and a Cloudflare Tunnel connector; a web terminal; per-device traffic; UPnP IGD, NAT-PMP and PCP; Prometheus metrics ([docs/services.md](docs/services.md)).
- **A web interface of its own.** LuCI with the image's theme, Corona, light and dark and usable on a phone, and a LuCI app for each piece of software it drives, all in Simplified Chinese.
- **Built for its CPUs.** Target packages build at `-O3` for each board's big.LITTLE cores, with one toolchain both boards share; GCC's warnings and UBSan builds hunt the undefined behavior that optimization turns into wrong code ([docs/optimization.md](docs/optimization.md), [docs/undefined-behavior.md](docs/undefined-behavior.md)).
- **Releases a router can trust.** Releases are signed in a job of their own, after the maintainer approves it, and the image trusts only the release keys. The router syncs its board's release to the data disk and upgrades from there ([docs/release-flow.md](docs/release-flow.md)).

## Boards

| Board | SoC | Boot disk | Description |
|---|---|---|---|
| NanoPi R4S | Rockchip RK3399 | SD card | [`boards/r4s.json`](boards/r4s.json) |
| NanoPi R6S | Rockchip RK3588S | eMMC | [`boards/r6s.json`](boards/r6s.json) |

A board is data: its description and its U-Boot fragments under `uboot/`. Every build and test step takes the board as an argument, and a release carries every board's set.

## Getting started

Builds run on Linux only (BTF needs pahole, and mold does not support macOS). The code-standard checks run on any host. Every tool comes from `flake.nix`, the same in a local VM and in CI; [docs/dev-setup.md](docs/dev-setup.md) sets up the VM, its build volume and the sandbox the tests need.

```sh
nix develop .#quality -c just check    # the code-standard checks; any host
export ORBYT_WORKDIR=/mnt/orbyt         # the build volume, outside the repository
nix develop -c just build r4s dev       # fetch, patch, toolchain, configure and build one board
nix develop -c just test r4s dev        # the system tests, against that build's image in the emulator
```

`just` lists every recipe; each runs the script of the same name in `scripts/`. A build's outputs, its images, its package repository and a `manifest.json` that hashes them, go to `$ORBYT_WORKDIR/out/<board>/<profile>`. Write the factory image to the boot disk once; every later upgrade is a single-slot `sysupgrade` ([docs/migration-single-to-ab.md](docs/migration-single-to-ab.md)).

Profiles, in `config/profiles`: `dev` for local builds, `ci` for the release build with every kmod, `ubsan` for a build whose packages trap on undefined behavior.

## Repository layout

| Path | Holds |
|---|---|
| `boards/` | One JSON description per board, checked against its schema |
| `config/` | The configuration seeds that profiles compose, the kernel configuration overlay, the packet marks (`marks.tsv`) |
| `feed/` | Orbyt's own OpenWrt package feed: among them the A/B tools, the data disk, release sync, metrics, honk, einat, and the LuCI apps and theme |
| `files/` | Files the image adds for upstream packages: first-boot defaults, sysctl settings |
| `patches/` | The series applied to the pinned `openwrt`, `packages`, `luci` and `daeuniverse` sources, and the emulator's QEMU and Pebble patches ([docs/patches.md](docs/patches.md)) |
| `upstream.lock` | The upstream commits every build uses, moved by the weekly bump ([docs/upstream-lock.md](docs/upstream-lock.md)) |
| `scripts/` | The entry points, one per `just` recipe, and their shell library in `scripts/lib/` |
| `tests/` | The system tests (pytest) and their harness, `orbyt_tests` |
| `openspec/` | The specifications in `openspec/specs`, and the changes that built them in `openspec/changes/archive` |
| `uboot/` | U-Boot's A/B logic and each board's fragments |
| `flake.nix`, `nix/` | The build, test and quality environments, and the signing tools |
| `docs/` | The documents below |

## Documentation

| Document | About |
|---|---|
| [dev-setup.md](docs/dev-setup.md) | The local VM, the build volume, building and testing |
| [conventions.md](docs/conventions.md) | The code standards `just check` enforces, naming, the shell library, the test harness's layers |
| [ab-layout.md](docs/ab-layout.md) | The two slots, their partitions and the U-Boot variables that pick one |
| [migration-single-to-ab.md](docs/migration-single-to-ab.md) | Moving a router from the single-slot image to A/B |
| [kernel.md](docs/kernel.md) | Where the kernel configuration comes from |
| [optimization.md](docs/optimization.md) | Compiler flags, the packages that opt out, what they cost |
| [undefined-behavior.md](docs/undefined-behavior.md) | Finding undefined behavior: warnings and UBSan |
| [patches.md](docs/patches.md) | Every patch: what it fixes, why, and its upstream status |
| [services.md](docs/services.md) | The services and how to use them |
| [ops.md](docs/ops.md) | The router's private configuration and secrets, and `config-push` |
| [release-flow.md](docs/release-flow.md) | From an upstream bump to a router's upgrade |
| [ci.md](docs/ci.md) | The workflows, their caches, and the record of build times |
| [upstream-lock.md](docs/upstream-lock.md) | `upstream.lock`'s format |
| [supply-chain/](docs/supply-chain/) | Reviews of the sources built from outside OpenWrt: honk's forks, rkbin |
| [validation/release.md](docs/validation/release.md) | The release pipeline's commands and its first release |

## How changes are made

Behavior is specified before it is built. Each capability has a spec under `openspec/specs`, whose every scenario has one system test that names it with an `@spec` marker, or an entry in `tests/verified-elsewhere.toml` naming the build or CI step that verifies it; `spec-coverage` fails on a scenario with neither. A change is proposed under `openspec/changes/<name>` (proposal, design, tasks and the specs' deltas), implemented, and archived into the specs.

Every change passes `just check`, which runs the same checks locally and in CI; `just fmt` applies the formatters. Pull requests run `check`, and `build` when they change more than documentation; `main` requires `check` and `upgrade-drill` ([docs/ci.md](docs/ci.md)). After a merge on GitHub, `main` goes to Codeberg as a fast-forward.

## Licence

Orbyt's code is under two licences, by where it runs.

- **The code that goes into the firmware** is under the GNU General Public License version 2 only ([LICENSES/GPL-2.0-only.txt](LICENSES/GPL-2.0-only.txt)): `files/`, `uboot/`, `config/` and `feed/`. Its device scripts load OpenWrt's shell libraries (`/lib/functions.sh`, `rc.common`, procd's) and its package Makefiles OpenWrt's make files, which OpenWrt licenses under the GPL version 2 only; code under the GPL version 3 cannot join them.
- **Everything else**, the build and release scripts, the tests, the Nix files, the CI workflows, the specs and the documentation, is under the GNU General Public License version 3 only ([LICENSE](LICENSE)).

Within `feed/`, the LuCI apps and theme (`feed/luci/`) are Apache-2.0 ([LICENSES/Apache-2.0.txt](LICENSES/Apache-2.0.txt)), as LuCI is, and the software of other authors that Orbyt packages (honk, doona, einat, bpf-linker, the zsh plugins) keeps its own licence, which its package's `PKG_LICENSE` names. Each patch under `patches/` changes another project's code and is under that code's licence.
