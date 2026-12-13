# Design

## Context

- Openwrt patch 0001 adds `hack-6.18/960-bbr3-tcp-add-BBRv3-congestion-control.patch`: pf-kernel a05ea4b4cef3 (pf-6.18), itself google/bbr's `v3` branch (tip 90210de, 2025-03-18, on Linux 6.13.7), rebased onto 6.18.66. It rewrites `net/ipv4/tcp_bbr.c` into BBRv3 under the name `bbr`, adds ECN support behind a route feature (`ecn_low`), and moves `TCP_CONG_WANTS_CE_EVENTS` to bit 5, clear of 6.18.y's AccECN flags.
- google/bbr's current release, `bbr-v3-2026-09-16-01` (674859761ded, on Linux 7.1-rc5), has thirteen kernel commits: twelve that extend the stack for BBR (rate samples with loss and in-flight data, a lost-skb callback, TLP events, a fast-ACK mode) and one that adds `net/ipv4/tcp_bbr3.c`, a congestion control of its own, `bbr3`, beside BBRv1. Its algorithm follows draft-ietf-ccwg-bbr: no ECN, PLB or `ecn_low`, a DRAIN gain of 1/2 for at most three rounds, a probing cwnd gain of 1/4, and loss-undo states. Its README: "This release of BBRv3 does not support ECN".
- pf-kernel takes the release only from 7.3; mainline (7.4-rc6 on 2026-12-12) has BBRv1 alone.
- `kmod-tcp-bbr` installs `12-tcp-bbr.conf` (`net.ipv4.tcp_congestion_control=bbr`); `/etc/init.d/sysctl` applies `/etc/sysctl.d/*.conf` in name order, then `/etc/sysctl.conf`.

## Goals / Non-Goals

**Goals:**
- BBRv3 as Google publishes it now, in the form upstream gives it: its own module and name, beside BBRv1.
- A port that is easy to check against upstream and to carry across kernel moves.
- BBRv1 a sysctl away, without another image.

**Non-Goals:**
- ECN for BBR: the release has none, and L4S-style ECN is Google's to add.
- iproute2's `ss` patch from the release, which prints BBRv3's extra diagnostic fields; `ss` shows `bbr3` and the fields BBRv1 has without it.
- A BPF struct_ops stub for the lost-skb callback: upstream has none, so a BPF congestion control cannot implement it, as before.

## Decisions

### D1. Google's commits, a patch each, ported to 6.18

Openwrt patch 0061 adds the thirteen commits as `hack-6.18/960-bbr3-01` to `-13`, each with its author, date and message, made with `git format-patch` from a tree of 6.18.66 with OpenWrt's generic and rockchip patches applied. Each port is noted in its message, in brackets, before the porter's sign-off:

- 6.18 keeps the rate sample code in `net/ipv4/tcp_rate.c`, which 7.1 moved into `tcp_input.c` and `tcp_output.c`: the hunks go there, and `tcp_set_tx_in_flight()` is defined there and declared in `tcp.h` for `tcp_write_xmit()` (02–04).
- 6.18 has no `cwnd_event_tx_start()` callback: `bbr3_cwnd_event()` takes `CA_EVENT_TX_START`, as 6.18's `bbr_cwnd_event()` does, and `bbr3_cwnd_event_tx_start()` becomes a helper without a kfunc entry (13).
- Context only: `struct tcp_congestion_ops`'s order (06), `tcp_disconnect()`'s reset of `rcv_collapse_credit` (09), `tcp_ack()`'s test of `tlp_high_seq` without `unlikely()` (12).

The series applies with `patch -F0` in OpenWrt's order and gives the tree it was made in; `net/` and `kernel/bpf/` compile for arm64 without a warning.

Alternatives considered: one patch with the whole release, as pf-kernel's: one file to refresh, but the authors, the messages and the mapping to upstream's commits are lost, and a port's change hides among 2,400 lines. Waiting for pf-kernel's port: only from 7.3, a kernel OpenWrt is far from.

### D2. BBRv3 as `bbr3`, BBRv1 beside it

`kmod-tcp-bbr3` follows `kmod-tcp-bbr`: `KCONFIG:=CONFIG_TCP_CONG_BBR3`, `AutoProbe`, and a sysctl file, `12-tcp-bbr3.conf`, that selects `bbr3`. Both packages are in the image; `12-tcp-bbr.conf` sorts first, so `bbr3` is the default. The generic configuration has the new symbol off, as for every other congestion control.

BBRv1 stays because the release's own reasons hold for a router too: BBRv3 coexists better with Reno and CUBIC and keeps queues and losses lower, BBRv1 keeps more throughput at random loss above about 2 %, and a site should be able to compare them (the release's commit message). `tcp_bbr.ko` is mainline's and small; `net.ipv4.tcp_congestion_control=bbr` in `/etc/sysctl.conf` selects it.

Alternatives considered: `tcp_bbr3.c` under the name `bbr`, replacing BBRv1 as 0001 did: one name for two algorithms, a test that must tell them apart by symbol, and a difference from upstream on every move. Only Orbyt's own sysctl file selecting `bbr3`: the package would not make its congestion control the default as `kmod-tcp-bbr` does.

### D3. No ECN

0001's ECN path ran only on a connection that negotiated ECN, over a route with `features ecn_low`, at a minimum RTT of 5 ms or less; Orbyt sets no such route and its iproute2 cannot. The release drops it, and with it `TCP_CONG_WANTS_CE_EVENTS`, `RTAX_FEATURE_ECN_LOW` and `TCPI_OPT_ECN_LOW`: the stack's ECN code is mainline's again, 6.18.y's AccECN included, so 0001's bit move has nothing left to move. ECN is negotiated as `net.ipv4.tcp_ecn` says, as with CUBIC.

### D4. Tests

`test_bbr3_is_the_default` reads `bbr3` and `fq`; the module's name is the proof the kallsyms check was for when two algorithms shared `bbr`. `test_bbr_stays_available` reads both names in `net.ipv4.tcp_available_congestion_control`. `test_bbr_source_stays_mainline` reads the diffs inside the series' kernel patches: `tcp_bbr3.c` is added, `tcp_bbr.c` untouched.

The bump's patch-step tests used the BBRv3 patch because it was first in the series and only added files, so it applied to a near-empty openwrt. 0061 comes last and changes two files: the tests now copy it alone into the series and write the lines its hunks expect into the stand-in openwrt first.

## Risks / Trade-offs

- [Code outside mainline] → the release is meant for wider testing (its README), as the branch 0001 came from was; BBRv1 stays a sysctl away.
- [Thirteen patches to carry on kernel moves] → a move that breaks one fails the kernel's build, naming it; one that only shifts its context applies with fuzz, so on every move `docs/kernel.md`'s check applies them without; it also has the refresh recipe.
- [Socket size] → `ICSK_CA_PRIV_SIZE` goes from 104 to 144 bytes, as with 0001; the skb control block's transmit timestamps are 32-bit microseconds, as with 0001.
- [Throughput at high random loss] → lower than BBRv1's above about 2 %; on such a path, select `bbr`.
