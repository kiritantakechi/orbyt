# Tasks

## 1. The move (design D1, D2, D4)

- [x] 1.1 Point `nixpkgs` at `nixos-26.11`; move both inputs' locks.

  Verify: `nix flake metadata` shows `nixpkgs` at `4d32be5ef474` and `nixpkgs-unstable` at `aa994752b268`.

- [x] 1.2 Offer the quality shell for `aarch64-darwin` alone; `docs/conventions.md` says so.

  Verify: `nix flake check --no-build --all-systems` passes.

- [x] 1.3 Give each command in a sandbox namespace that namespace's sysfs (design D4).

  Verify: inside the sandbox's user namespace, a namespace's `/sys/class/net` lists its own links alone, and tailscaled 1.106.3 opens `tailscale0` there and stops on SIGTERM; `test_internet_hosts_see_their_own_links_in_sysfs` checks the links under `just test`.

- [x] 1.4 Answer over TCP in the Cloudflare stand-in's DNS (design D4).

  Verify: the stand-in answers a TXT query over UDP and over TCP, two queries on one TCP connection, and through dnsmasq forwarding over either; `test_the_zone_s_records_resolve` asks over both under `just test`.

- [x] 1.5 Give Pebble its certificates' life in a profile (design D4).

  Verify: Pebble 2.10.1's source reads `profiles` and ignores `certificateValidityPeriod`; `test_the_certificate_is_issued_for_the_name` checks the certificate expires within six days, and `test_a_certificate_due_is_renewed_and_served` renews it, under `just test`.

## 2. Verification (design D3, D5)

- [x] 2.1 Build the patched Pebble and QEMU.

  Verify: Pebble 2.10.1 applies the patch and passes its own tests; `docs/patches.md` records it.

- [x] 2.2 `just check` and `just unit-test` on 26.11's tools.

  Verify: both pass.

- [x] 2.3 Build the host stage with GCC 16 from a cold tree.

  Verify: CI's `host-toolchain` (run 48908024535) builds the host tools, the cross toolchain and Go's and Rust's anew. A cloud build compiled every host tool, then its container was recycled.

- [x] 2.4 CI on the branch.

  Verify: the host stage builds anew; every job passes on both boards; the run is recorded in `docs/ci.md`. Run 49031798891 on 1ef15c1, after 48908024535 built the host stage anew.
