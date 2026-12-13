# Proposal

## Why

On 2026-12-13 the maintainer asked whether the firmware's BBRv3 patch is current ("我们的BBRv3补丁新吗"). It is not: openwrt patch 0001 carries pf-kernel's port of google/bbr's `v3` branch of 2025-03, which replaces BBRv1 under its name, `bbr`. Google's current release, branch `bbr-v3-2026-09-16-01` (674859761ded, on Linux 7.1-rc5), is a different algorithm, following draft-ietf-ccwg-bbr, and a module of its own, `tcp_bbr3`, named `bbr3`, beside BBRv1. Mainline still has BBRv1 alone. The maintainer chose to follow upstream fully ("最现代激进的做法是什么", "迁移到最新的bbr3吧，代码现代通用美观").

## What Changes

- **BBRv3 from Google's current release** (openwrt patch 0061): the release's thirteen kernel commits, a hack patch each, ported to 6.18; `kmod-tcp-bbr3` packages `tcp_bbr3` and makes `bbr3` the default congestion control.
- **BBRv1 as mainline has it, beside BBRv3**: openwrt patch 0001 goes, so `bbr` is mainline BBRv1 again; `kmod-tcp-bbr` stays in the image as a fallback a sysctl selects.
- **No ECN in BBR**: the release has none; the old ECN path never ran on the router, and 0001's move of a congestion control flag clear of AccECN's goes with it.
- **Tests** read `bbr3` as the default and `bbr` as available, and audit that the kernel patches leave BBRv1's source alone.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `firmware/kernel`: BBRv3 as default congestion control (`bbr3`, BBRv1 available as `bbr`); BBRv3 is the only kernel source change (BBRv1's source stays mainline's).

## Impact

- `patches/openwrt/0001` removed (its number stays unused), `patches/openwrt/0061` added: thirteen `hack-6.18/960-bbr3-*` patches, `kmod-tcp-bbr3`, its sysctl file, and the new symbol off in the generic configuration.
- `config/kernel.seed` selects `kmod-tcp-bbr3` beside `kmod-tcp-bbr`; `scripts/image-audit.sh` requires both.
- The kernel and every module are built anew; the image gains `tcp_bbr3.ko` and keeps `tcp_bbr.ko`, now BBRv1.
- Tests: `tests/firmware/test_kernel.py`; `tests/release/test_upstream_bump.py` runs the patch step with the BBRv3 patch alone, since it is no longer the first of the series.
- `docs/kernel.md`: the congestion control, the fallback, and how to refresh the patches on a kernel move.
