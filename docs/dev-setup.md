# Local development environment

Firmware builds run exclusively on Linux hosts because kernel BTF generation (`pahole`) and the `mold` linker target Linux. On macOS workstations, builds run inside an OrbStack NixOS virtual machine backed by a loop-mounted ext4 image on an external SSD. Both local VMs and CI runners consume `flake.nix`, guaranteeing identical host toolchains everywhere.

## 1. NixOS virtual machine

Create an `arm64` OrbStack NixOS virtual machine named `nixos`:

```sh
orb create nixos nixos      # skip if already created
```

OrbStack mounts macOS `/Users` and `/Volumes` at matching paths inside the VM (with external volumes accessible under `/mnt/mac/Volumes/<volume>`), so repository paths match across host and guest. Below, `<repo>` denotes the repository checkout path, `<user>` the VM username, and `<volume>` the external SSD volume name.

Enable Nix flakes either per shell session:

```sh
export NIX_CONFIG="experimental-features = nix-command flakes"
```

or persistently inside `~/.config/nix/nix.conf` in the VM:

```ini
experimental-features = nix-command flakes
```

## 2. External ext4 build volume

OpenWrt builds create hundreds of thousands of small files and require a case-sensitive filesystem. Placing an ext4 loopback image on an external SSD and mounting it inside the Linux VM keeps metadata-heavy small-file I/O on native Linux ext4 while `virtiofs` handles only sequential block transfers—avoiding wear and capacity pressure on the macOS internal SSD.

One-time allocation and formatting:

```sh
# On macOS: disable Spotlight indexing on the external SSD and preallocate 112 GiB.
touch /Volumes/<volume>/.metadata_never_index
mkfile -n 112g /Volumes/<volume>/orbyt-work.ext4

# Inside the VM: format ext4 owned by <user> and mount at /mnt/orbyt.
orb -m nixos -u root <repo>/scripts/workdir-mount.sh --format --owner <user> /mnt/mac/Volumes/<volume>/orbyt-work.ext4
```

After a VM restart, remount the existing image (idempotent; never reformats without `--format`):

```sh
orb -m nixos -u root <repo>/scripts/workdir-mount.sh /mnt/mac/Volumes/<volume>/orbyt-work.ext4
```

`workdir-mount.sh` accepts the image path as an argument (or via `ORBYT_WORKDIR_IMAGE`) and mounts it at `/mnt/orbyt` with direct loop I/O so the guest page cache does not double-buffer the host volume. Always run `orb -m nixos -u root <repo>/scripts/workdir-unmount.sh` before disconnecting the SSD or sleeping the Mac to prevent ext4 journal corruption.

## 3. Sandbox kernel modules

The QEMU test sandbox runs `pppd` for its emulated ISP (`ppp_generic`, `ppp_async`, and an accessible `/dev/ppp` node) and a kernel WireGuard peer (`wireguard`). Load those modules after each VM boot:

```sh
orb -m nixos -u root sh -c 'NIX_CONFIG="experimental-features = nix-command flakes" nix shell nixpkgs#kmod -c <repo>/scripts/sandbox-prepare.sh'
```

`just env-report` verifies sandbox readiness and prints this command if PPP or WireGuard support is missing; CI runs the same logic via `scripts/runner-prepare.sh`.

## 4. Building and testing

Every build targets a board declared in `boards/` (`r4s` or `r6s`) and a profile in `config/profiles` (`dev`, `ci`, or `ubsan`):

```sh
cd <repo>
export NIX_CONFIG="experimental-features = nix-command flakes"
export ORBYT_WORKDIR=/mnt/orbyt
# Emulator runtime state defaults to ~/.cache/orbyt/test on the VM's local disk
# unless overridden via ORBYT_TESTDIR.
nix develop -c just build r4s dev  # validate board, fetch, patch, build toolchain, configure, and build
```

Individual pipeline stages can also run standalone:

```sh
just boards                  # list supported boards: ["r4s","r6s"]
just fetch
just patch
just toolchain-build dev     # build the shared board-neutral toolchain
just config r6s dev
just env-report
```

All boards share a single OpenWrt checkout and one board-neutral toolchain (`just toolchain-build`) comprising the GCC/musl cross toolchain, OpenWrt's host Rust toolchain (`staging_dir/host`), and host Go (`staging_dir/hostpkg`). `just build` refreshes the shared toolchain automatically whenever recorded compiler flags, C library selection, host build environment, `toolchain/` sources or patches, or generic kernel header inputs change (verified on every `make` invocation via openwrt patch 0014).

Target packages compile in isolated per-board directories (`build_dir/target-*_<board>`, `staging_dir/target-*_<board>`, `bin/<board>`), so building one board never overwrites another's build tree, and any board build that attempts to recompile toolchain stages fails immediately. When the shared toolchain rebuilds, each board invalidates and recompiles its target packages on its next build. Final artifacts land in `$ORBYT_WORKDIR/out/<board>/<profile>`, ready for `just test <board> <profile>`.

Incremental builds recompile only affected targets: `just patch` switches patched commits in a single Git checkout so unchanged files retain their `mtime`, and package build stamps incorporate source content and target compiler flags. Language compiler caches persist alongside the source tree in `$ORBYT_WORKDIR/compiler-cache` (`ccache/` with `config/ccache.conf`, `go-build/`, and `sccache/`), symlinked into the tree so cache entries survive clean checkouts.

Typical disk footprint on the 112 GiB work volume:

- **Per-board `dev` build (`build_dir/target-*_<board>` + `staging_dir/target-*_<board>`)**: ~23 GB (16–17 GB packages and kernel, ~5 GB Rust `libstd` build artifacts, ~1 GB staging).
- **Shared host and cross toolchains**: ~13 GB (5 GB host tools, 4 GB GCC/musl toolchain, 1.5 GB Go and host packages, 2.5 GB staged binaries), plus ~4 GB upstream Git repositories and `dl/` tarballs, and ~12 GB across compiler caches (4 GB `ccache`, ~7 GB Go build cache, ~0.5 GB `sccache`).
- With both boards built, total usage is roughly 75 GB. To reclaim space safely, delete `build_dir/target-*_<board>` (warm compiler caches accelerate the next build) or remove stale emulator runs under `$ORBYT_TESTDIR/emu`.

Operational notes:

- Build and test scripts enter their FHS wrappers (`orbyt-build-fhs` or `orbyt-test-fhs`) automatically.
- Invoking build scripts directly on macOS exits immediately with a clear diagnostic and creates zero directories.
- `just check` and `just fmt` run natively on Linux and Apple-silicon macOS ([conventions.md](conventions.md)); `just unit-test` runs build-independent Rust and Python unit tests in roughly one minute on Linux.
- Keep `ORBYT_TESTDIR` (default `~/.cache/orbyt/test`) on the VM's native virtual disk rather than `/mnt/orbyt`: ext4 journal flushes over an external USB loopback volume can stall QEMU disk and network deadlines under burst writes, whereas the VM's internal disk flushes in milliseconds. Setting modest guest dirty-page caps (`vm.dirty_bytes = 268435456`, `vm.dirty_background_bytes = 67108864` in `/etc/nixos/configuration.nix`) further smooths writeback latency.
- Run one heavy build or board emulation suite at a time per VM.
- When testing untracked files before `git add`, invoke `nix develop path:.` because Git-backed Nix flakes evaluate tracked files only.

## 5. Hardware serial console

Bootloader and early-boot debugging on physical hardware uses a 3.3V USB-TTL serial adapter attached to the board's UART header at `1500000` baud (`8N1`, no flow control) on both NanoPi R4S and NanoPi R6S.
