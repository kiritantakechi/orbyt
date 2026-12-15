# Tasks

## 1. Image (design D1)

- [x] 1.1 `99-orbyt-lan-wireguard` and `keep.d/orbyt-lan-wireguard`: `lan_wg` once, where the `wg` zone exists.

  Verify: run against a scratch uci configuration with the zone, twice: one forwarding, and the second run changes nothing; without the zone, no forwarding and the marker; shellcheck passes.

## 2. Documents and tests (design D2)

- [x] 2.1 `docs/services.md`, `docs/conventions.md`, 92's comment, the skeleton's `network.uci.tmpl` comment.
- [x] 2.2 `tests/services/test_vpn.py`: a LAN host reaches wg-peer at its address in the tunnel and ts-peer at its tailnet address, a TCP connection and a UDP datagram each.

  Verify: `just check` passes; `openspec validate --all --strict` passes.

## 3. Verification

- [ ] 3.1 CI on the branch: every suite passes on both boards, services/vpn's two new tests among them.
- [ ] 3.2 The run's row in `docs/ci.md`.
