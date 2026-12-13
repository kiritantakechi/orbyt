# Design

## Context

- `flake.nix` has two inputs: `nixpkgs` (`nixos-26.05`), which supplies the build environment, the test environment's peers and the quality tools, and `nixpkgs-unstable`, for the newest uv and the emulator's QEMU, dtc, U-Boot tools and erofs-utils (r4s-build-foundation D10, nixpkgs-2605 D3).
- The toolchain's key and record name the host environment (nixpkgs-2605 D4): a new `nixpkgs` builds the host side anew, in CI and in a local tree, and nothing else needs to change for it.
- The quality shell is offered for `x86_64-darwin` and `aarch64-darwin`; builds and tests run on Linux only.

## Goals / Non-Goals

**Goals:**
- A supported nixpkgs release for every host tool before 26.05's end of life, with both boards and every check passing on it.

**Non-Goals:**
- Dropping `nixpkgs-unstable`: 26.11 has the same uv, QEMU, dtc, U-Boot tools and erofs-utils today, but the input is there to stay ahead of the release (r4s-build-foundation D10).
- The host LLVM for BPF objects stays `llvmPackages_21`, 26.11's default too.

## Decisions

### D1. Both inputs, one lock update

`nixpkgs.url` follows `nixos-26.11`; the lock moves `nixpkgs` to the channel's head of 2026-12-08 and `nixpkgs-unstable` to its head of 2026-12-10. One move of the host environment costs one rebuild of the host stage; moving the second input later would cost a second rebuild of the emulator for nothing.

### D2. No quality shell for Intel Macs

Nixpkgs 26.11 builds nothing for `x86_64-darwin` and evaluates no package for it. The flake's Darwin systems are `aarch64-darwin` alone, and `quality/code-standards` says which macOS the checks run on. An Intel Mac reaches the checks through a Linux VM, as every build does.

### D3. The patched peers on their new versions

Pebble's patch (`patches/pebble`, `>=` for the reuse percentage) applies to 2.10.1 with an offset of 20 lines, and 2.10.1's own tests pass with it: its `makeAuthorizations` still compares with `>`. QEMU's patch applies to the same 11.1.2 as before.

### D4. What the new peers ask of the sandbox

Tailscale 1.106's wireguard-go opens a TUN with one queue per CPU and checks them under `/sys/class/net/<tun>/queues`, which must be the sysfs of the caller's network namespace. The sandbox entered its namespaces with `nsenter --net` alone, so a command saw the outer namespace's sysfs, and ts-peer's tailscaled exited with "cannot acquire all active queues". Each command in a namespace now gets a mount namespace of its own with the namespace's sysfs on /sys (`Netns.argv`), as `ip netns exec` gives one; nothing else about the command changes, and a signal still reaches it.

Pebble 2.10 asks its resolver over TCP alone (its #540), and the ISP's resolver forwards over TCP what it was asked over TCP. The Cloudflare stand-in's DNS answered over UDP alone, so dnsmasq refused every challenge lookup ("network error") and no certificate was issued. The stand-in answers over TCP too, each message after its length and several on one connection (RFC 7766), as Cloudflare's servers do.

Pebble 2.7 and later take a certificate's life from a profile and no longer read `certificateValidityPeriod`, so the sandbox's certificates lived Pebble's default 90 days, not six. Their renewal, by Pebble's renewal information, then fell 60 days on, and the renewal test set the router's clock there, past the 30 days of the sandbox's own certificates: the router no longer trusted Pebble's, and the renewal never reached it. The sandbox gives Pebble a default profile of six days, and the issuance test checks the certificate's life.

### D5. Verified where the tools run

- The dev shells evaluate for every system the flake offers; `just check` and the unit tests pass with 26.11's quality tools.
- The host stage builds from a cold tree with GCC 16 and Python 3.14 on the host: the host tools, the cross toolchain and the host packages (Rust, Go, bpf-linker, doona). CI's `host-toolchain` job does it: a cloud session's container does not last a three-hour build.
- CI on the branch builds the host stage anew and then both boards, and runs every suite.

## Risks / Trade-offs

- [GCC 16 on the host] A host tool or host package that builds with GCC 15 may not with 16 (new diagnostics as errors, a newer default C++ standard). → CI's host stage finds it before any board builds; a fix goes in `patches/` with its write-up, as any other. None was needed.
- [Intel Macs] A maintainer on an Intel Mac loses the native quality shell. → The Linux VM that builds also runs the checks.
