# Tasks

## 1. Kernel (design D1–D3)

- [x] 1.1 Port google/bbr `bbr-v3-2026-09-16-01`'s thirteen kernel commits to 6.18.66, a commit each, each port noted in its message.
- [x] 1.2 Openwrt patch 0061: the series as `hack-6.18/960-bbr3-01` to `-13`, `kmod-tcp-bbr3` with `12-tcp-bbr3.conf`, `# CONFIG_TCP_CONG_BBR3 is not set` in the generic configuration; openwrt patch 0001 removed.
- [x] 1.3 `config/kernel.seed` selects `kmod-tcp-bbr3` beside `kmod-tcp-bbr`; `scripts/image-audit.sh` requires both.

  Verify: the series applies with `patch -p1 -F0` in OpenWrt's order and gives the tree it was made in; `net/` and `kernel/bpf/` compile for arm64 with `CONFIG_TCP_CONG_BBR=m` and `CONFIG_TCP_CONG_BBR3=m`; the openwrt series applies with `git am` on its pinned tree.

## 2. Tests (design D4)

- [x] 2.1 `tests/firmware/test_kernel.py`: `bbr3` the default, `bbr` available, connections on `bbr3`, BBRv1's source untouched.
- [x] 2.2 `tests/release/test_upstream_bump.py`: the patch step with the BBRv3 patch alone, on its expected lines.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the static tests pass.

## 3. Firmware

- [x] 3.1 Every suite passes in CI on both boards.

## 4. Documents

- [x] 4.1 `docs/kernel.md`: the congestion control, the fallback, no ECN, and how to refresh the patches on a kernel move.
