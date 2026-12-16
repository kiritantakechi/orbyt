# Tasks

## 1. Image (design D1)

- [x] 1.1 `89-orbyt-name`: dnsmasq's domain `internal` and local domain `/internal/` while the configuration holds the package's `lan` and `/lan/`.
- [x] 1.2 LuCI's release page: `orbyt.internal` among the addresses it waits for after an upgrade without the settings.

  Verify: run against scratch uci configurations made of dnsmasq's `dhcp.conf`, twice each: the package's moves to `internal` and `/internal/` and the second run changes nothing; one with `home.arpa`, one with only `local` changed and one with neither option stay as they were; shellcheck passes.

## 2. Documents and tests (design D2)

- [x] 2.1 `docs/ops.md`, `docs/services.md`, `docs/conventions.md`.
- [x] 2.2 `DEFAULT_DOMAIN`; `tests/network/test_dns.py`: the LAN's names under it, a name under `internal` no host holds, an upgrade from `lan`; `tests/services/test_vpn.py`: the names the VPNs' devices resolve.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the unit tests pass.

## 3. Verification

- [ ] 3.1 CI on the branch: every suite passes on both boards, network/dns's two new tests among them, and the PR drill's upgraded router equals a fresh install.
- [ ] 3.2 The run's row in `docs/ci.md`.
