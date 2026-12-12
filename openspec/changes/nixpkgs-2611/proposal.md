# Proposal

## Why

The flake's `nixpkgs` follows `nixos-26.05`, which gets bug and security fixes until 2026-12-31 and none after. NixOS 26.11 was released on 2026-12-03; nixpkgs-2605 left this move to a change of its own, once 26.11 was out.

## What Changes

- `flake.nix`'s `nixpkgs` follows `nixos-26.11`, and `flake.lock` pins its head of 2026-12-08 (`4d32be5ef474`). `nixpkgs-unstable`, for uv and the emulator's tools, moves to its head of 2026-12-10 (`aa994752b268`) in the same lock update.
- The host tools move with it: GCC 15.3 to 16.2, Python 3.13 to 3.14 and Go 1.26 to 1.27 in the build environment, the tests' peers (Pebble 2.6.0 to 2.10.1, Kea 3.0 to 3.2, Tailscale 1.104 to 1.106), the quality tools as they are in 26.11. The toolchain key covers the environment, so the host stage and every toolchain build anew once.
- The test sandbox gives each command in a network namespace that namespace's sysfs, as `ip netns exec` does: Tailscale 1.106 checks its TUN's queues there.
- The Cloudflare stand-in's DNS answers over TCP as well as UDP: Pebble 2.10 asks over TCP alone.
- Pebble's six-day certificates come from a profile, which Pebble 2.10 reads in place of `certificateValidityPeriod`.
- **BREAKING (hosts):** the quality shell no longer offers Intel Macs (`x86_64-darwin`): Nixpkgs 26.11 builds nothing for them. Apple silicon Macs and Linux keep it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality/code-standards`: "One command to check and format" runs on macOS on Apple silicon and on Linux.

## Impact

- `flake.nix`, `flake.lock`; the toolchain's record and key name the new environment by themselves (nixpkgs-2605 D4).
- CI: the branch's first run and main's first run after the merge each build the host stage anew (about 3 hours each). The emulator (patched QEMU and Pebble) builds anew under its new key.
- `tests/orbyt_tests/sandbox/net.py` (`Netns.argv`), `tests/orbyt_tests/sandbox/cloudflare_dns.py`, `tests/orbyt_tests/sandbox/internet.py`, `tests/unit/test_net.py`, `tests/unit/test_cloudflare.py`, `tests/services/test_certificates.py`.
- `docs/conventions.md`, `docs/patches.md` (Pebble's patch on 2.10.1).
