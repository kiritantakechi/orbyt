# Tasks

## 1. The pins and the series

- [x] 1.1 `upstream.lock` at the heads of 2026-12-24.
- [x] 1.2 The series refreshed; openwrt 0072 and packages 0002, 0011–0013, 0016–0018, 0039, 0040, 0049 and 0050 dropped; openwrt 0062 a patch to uclient.

  Verify: `just patch`; each package's patches apply to its source without fuzz, the kernel's to 6.18.68 among them.

## 2. Rust from OpenWrt (design D1, D2)

- [x] 2.1 Openwrt patches 0073 to 0075; the options in `config/toolchain.seed`.
- [x] 2.2 The toolchain's scripts and record without a Rust library; sccache from the tree.

  Verify: `tests/build/boards`, `tests/unit`; a toolchain packed, unpacked into a fresh tree and found up to date; `tests/firmware/test_toolchain.py` on a build.

## 3. The Rust packages (design D3, D4)

- [x] 3.1 `feed/devel/cargo.mk`; honk, einat and orbyt-daemons on `include/rust-package.mk`.
- [x] 3.2 bpf-linker on `include/rust-host-build.mk`, with rustc's shared LLVM.

  Verify: `just build r4s dev`; honk's eBPF object loads on the emulated router (network/transparent-proxy).

## 4. Documents

- [x] 4.1 `docs/patches.md`, `docs/optimization.md`, `docs/ci.md`, `docs/ci-caches.md`, `docs/dev-setup.md`, `docs/kernel.md`, `docs/upstream-lock.md`, `docs/undefined-behavior.md`, `docs/supply-chain/honk.md`.

  Verify: `just check`.

## 5. Verification

- [x] 5.1 CI on the branch: every suite passes on both boards.

  Seen: build 51573239517 on d1c1557 (2026-12-24), every suite and both drills, each job on its first attempt.
