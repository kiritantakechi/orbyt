# Orbyt

Orbyt is a custom OpenWrt firmware distribution for the FriendlyElec NanoPi R4S and NanoPi R6S. Every image is built reproducibly from pinned upstream commits and a reviewed patch series, verified by booting the shipped artifact in QEMU across a full network sandbox, and published as an attested, cryptographically signed release after passing an automated upgrade drill from the previous stable release on every board.

Source code, CI workflows, and releases live at [github.com/kiritantakechi/orbyt](https://github.com/kiritantakechi/orbyt).

## Key capabilities

- **Dual-slot A/B updates with automatic rollback.** Each board's boot disk holds two complete system slots (`A` and `B`). Upgrades write only the inactive slot and boot it on trial; a post-boot health check confirms the slot, or U-Boot automatically falls back to the previous slot after three unconfirmed boots ([docs/ab-layout.md](docs/ab-layout.md)).
- **eBPF and nftables datapath.** PPPoE WAN dial-up with DHCPv6 prefix delegation; unified rule-based transparent proxying backed by `sing-box` or `honk`, keeping direct flows in the kernel; endpoint-independent full-cone NAT44 via `einat` with automatic kernel masquerade fallback; `cake` upload shaping and DSCP classification via `qosify`; software flowtable offloading.
- **USB data-disk services.** Btrfs storage on an external USB SSD with daily read-only snapshots; declarative Podman application containers; in-kernel SMB3 file sharing via `ksmbd` with WS-Discovery and mDNS/DNS-SD announcements; WireGuard and Tailscale VPNs; Cloudflare dynamic DNS, DNS-01 ACME certificates, and Cloudflare Tunnel connectivity; browser-based root terminal; per-device traffic accounting; UPnP IGD, NAT-PMP, and PCP port mapping; Prometheus node metrics ([docs/services.md](docs/services.md)).
- **Custom web management interface.** LuCI paired with the Corona theme (responsive light and dark modes with zero external network dependencies) and dedicated LuCI applications for Orbyt services, fully localized in Simplified Chinese.
- **Per-board CPU optimization and sanitizer verification.** Target packages compile at `-O3` with LTO, `mold`, and per-board big.LITTLE `-mcpu` tuning from a shared board-neutral toolchain, backed by `-D_FORTIFY_SOURCE=3`, strong stack protection, PIE, GCC UB-indicative warning audits, and weekly trapping UBSan runs ([docs/optimization.md](docs/optimization.md), [docs/undefined-behavior.md](docs/undefined-behavior.md)).
- **Isolated signing and attested releases.** Release artifacts are signed in a dedicated maintainer-approved environment, attested with Sigstore SLSA build provenance, and published as immutable GitHub Releases. Routers sync their board's verified release to the data disk and upgrade locally ([docs/release-flow.md](docs/release-flow.md)).

## Supported boards

| Board | SoC | Boot disk | Description |
|---|---|---|---|
| NanoPi R4S | Rockchip RK3399 | microSD card | [`boards/r4s.json`](boards/r4s.json) |
| NanoPi R6S | Rockchip RK3588S | eMMC | [`boards/r6s.json`](boards/r6s.json) |

Each board is defined declaratively by its JSON description under `boards/` and its U-Boot configuration fragments under `uboot/`. All build, test, and release scripts take the board identifier as an argument, and every published release carries the complete artifact set for all supported boards.

## Getting started

Firmware builds require a Linux host (`pahole` BTF generation and `mold` target Linux). Static checks and formatting also run on Apple-silicon macOS. All host tools are pinned in `flake.nix` so local VMs and CI runners execute identical versions; see [docs/dev-setup.md](docs/dev-setup.md) for local VM, build-volume, and sandbox setup.

```sh
nix develop .#quality -c just check    # run all static checks (Linux or macOS)
export ORBYT_WORKDIR=/mnt/orbyt         # external case-sensitive build volume
nix develop -c just build r4s dev       # fetch, patch, build toolchain, configure, and build
nix develop -c just test r4s dev        # boot the built image in QEMU and run system tests
```

`just` lists all available recipes, each mapping one-to-one to `scripts/<name>.sh`. Build outputs—factory and upgrade images, signed/unsigned package repositories, and `manifest.json`—are written to `$ORBYT_WORKDIR/out/<board>/<profile>`. Flash the factory image once ([docs/install.md](docs/install.md)); subsequent upgrades write the inactive slot via `orbyt-update` or `sysupgrade`.

Build profiles are defined in `config/profiles`: `dev` for local iteration, `ci` for full release builds including all kernel modules, and `ubsan` for undefined-behavior trap builds.

## Repository layout

| Path | Contents |
|---|---|
| `boards/` | Per-board JSON hardware and emulator descriptions validated against a strict schema |
| `config/` | Profile seed compositions, kernel config overlay, `ccache` config, and packet-mark registry (`marks.tsv`) |
| `crates/` | Rust workspace for Orbyt's device daemons (`orbyt-daemon`, `orbyt-discovery`, `orbyt-proxy`, `orbyt-terminal`) |
| `feed/` | Orbyt OpenWrt package feed: A/B slot tools, data disk, release sync, metrics, proxy engine/backends, `einat`, Tailscale relays, and LuCI apps/theme |
| `files/` | Base filesystem overlays for upstream packages: first-boot `uci-defaults`, sysupgrade hooks, `qosify`, and `sysctl.d` |
| `patches/` | Contiguous subsystem-ordered patch series for `openwrt`, `packages`, `luci`, `qemu`, and `pebble` ([docs/patches.md](docs/patches.md)) |
| `upstream.lock` | Pinned upstream repository URLs, commit SHAs, and commit timestamps ([docs/upstream-lock.md](docs/upstream-lock.md)) |
| `scripts/` | Build, test, quality, ops, and release entry points plus modular POSIX shell libraries in `scripts/lib/` |
| `tests/` | `pytest` unit and QEMU system test suites and the four-layer `orbyt_tests` harness |
| `openspec/` | Active capability specifications in `openspec/specs/` and change history in `openspec/changes/` |
| `uboot/` | Shared U-Boot A/B trial-boot logic and per-board configuration fragments |
| `flake.nix`, `nix/` | Reproducible Nix build, test, quality, and release-signing environments |
| `docs/` | Architecture, operations, patch, CI, and supply-chain documentation |

## Documentation

| Document | Topic |
|---|---|
| [dev-setup.md](docs/dev-setup.md) | Local Linux VM setup, ext4 build volume, incremental builds, and sandbox preparation |
| [install.md](docs/install.md) | Verifying and flashing the factory image, eMMC/maskrom installation, and bootloader recovery |
| [conventions.md](docs/conventions.md) | Static checks enforced by `just check`, shell/Python/Rust/LuCI conventions, and test-harness layering |
| [ab-layout.md](docs/ab-layout.md) | Dual-slot partition layout, U-Boot environment variables, trial deadline, and serial recovery |
| [kernel.md](docs/kernel.md) | Kernel configuration layers, BBRv3 congestion control, KSPP hardening, and QEMU virt drivers |
| [optimization.md](docs/optimization.md) | Per-board compiler flags, LTO/hardening policies, package opt-out registers, and image footprint |
| [undefined-behavior.md](docs/undefined-behavior.md) | GCC UB-indicative warning audits and weekly trapping UBSan verification |
| [patches.md](docs/patches.md) | Patch series conventions, upstream status vocabulary, and technical write-ups for upstream-bound patches |
| [services.md](docs/services.md) | Web UI, Btrfs data disk, Podman containers, SMB3, WireGuard/Tailscale, DDNS, ACME, Tunnel, terminal, NAT, and daemon privileges |
| [ops.md](docs/ops.md) | Encrypted private configuration repository (`sops` + post-quantum `age`), proxy model, and atomic `config-push` |
| [release-flow.md](docs/release-flow.md) | End-to-end pipeline from weekly upstream bumps through signing, upgrade drills, provenance attestation, and device sync |
| [ci.md](docs/ci.md) | GitHub Actions workflows, stage pipeline, test suites, security model, and job durations |
| [ci-caches.md](docs/ci-caches.md) | CI cache keys, GHCR attested toolchain registry, compiler cache trimming, and quota management |
| [upstream-lock.md](docs/upstream-lock.md) | `upstream.lock` format, deterministic fetch/patch mechanics, and `pin-audit` |
| [supply-chain/](docs/supply-chain/) | Supply-chain audits of external dependencies (`honk` forks, Rockchip `rkbin`, and Rust daemon crates) |

## Development workflow

System behavior is specified before implementation. Every capability lives under `openspec/specs/<domain>/<capability>/spec.md`, and every scenario maps either to a single `@spec`-decorated test under `tests/` or to an entry in `tests/verified-elsewhere.toml`; `spec-coverage` fails on unmapped or duplicate scenarios. Changes are planned under `openspec/changes/<name>/` (proposal, delta specs, design, and tasks), verified, and archived into the main specifications.

Every change must pass `just check` locally and in CI; `just fmt` runs all formatters. Pull requests run `check.yml` unconditionally and `build.yml` whenever non-documentation files (or test-parsed documents) change. Merging into `main` requires passing `check` and `upgrade-drill` ([docs/ci.md](docs/ci.md)).

## License

Orbyt uses two primary licenses aligned with the upstream components each directory links or integrates with:

- **GPL-2.0-only** ([LICENSES/GPL-2.0-only.txt](LICENSES/GPL-2.0-only.txt)) covers `files/`, `uboot/`, `config/`, and `feed/` (except as noted below). Device scripts source OpenWrt shell libraries (`/lib/functions.sh`, `/etc/rc.common`, `procd.sh`) and package Makefiles include OpenWrt build rules licensed under GPL-2.0-only.
- **GPL-3.0-only** ([LICENSE](LICENSE)) covers everything else: the standalone Rust daemons (`crates/`), host build and release scripts (`scripts/`), test suites and harness (`tests/`), Nix expressions (`flake.nix`, `nix/`), CI workflows (`.github/`), specifications (`openspec/`), and documentation (`docs/`, `README.md`). `orbyt-proxy` links `ring`, whose BoringSSL-derived code is licensed under Apache-2.0 (compatible with GPL-3.0-only, incompatible with GPL-2.0-only).

Within `feed/`, LuCI applications and the Corona theme (`feed/luci/`) are licensed under **Apache-2.0** ([LICENSES/Apache-2.0.txt](LICENSES/Apache-2.0.txt)) matching upstream LuCI. Third-party software packaged by Orbyt (`honk`, `doona`, `sing-box`, `sing-box-dashboard`, `einat`, `bpf-linker`, and `zsh-plugins`) retains its upstream license as declared in each package's `PKG_LICENSE`. Patches under `patches/` carry the license of the upstream project they modify.
